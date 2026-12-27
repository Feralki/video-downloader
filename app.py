"""Kura - a small desktop window for yt-dlp."""
import base64
import hashlib
import json
import mimetypes
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import traceback
import urllib.request
import uuid
from pathlib import Path
from urllib.parse import urlparse

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
SETTINGS = DATA / "settings.json"
WINDOWS = os.name == "nt"
INSTALLED = (HERE / "runtime").is_dir()  # put there by the installer
NO_WINDOW = 0x08000000 if WINDOWS else 0
CPU_ENCODER = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p"]

SITES = {
    "youtube": ("youtube.com", "youtu.be"),
    "twitch": ("twitch.tv",),
    "tiktok": ("tiktok.com",),
    "instagram": ("instagram.com",),
    "x": ("x.com", "twitter.com"),
}
FULL_FETCH_LIMIT = 30 * 60  # clips from videos shorter than this: grab it all fast, then cut
MIN_SIZE = (900, 640)
REPO = "Feralki/video-downloader"
LATEST_URL = f"https://api.github.com/repos/{REPO}/releases/latest"
SETUP_PREFIX = f"https://github.com/{REPO}/releases/download/"
X_WAYS = ("graphql", "syndication")  # X blocks the first one without a login, so try the second
QUALITIES = {"best", "1080", "720", "480"}


# ---------- helpers ----------

def python_exe():
    """Use python.exe, not pythonw.exe, so yt-dlp's output can be read."""
    exe = Path(sys.executable)
    if exe.name.lower() == "pythonw.exe":
        return str(exe.with_name("python.exe"))
    return str(exe)


_ffmpeg_lock = threading.Lock()


def ffmpeg_path():
    """Copy the bundled FFmpeg to a plainly named file that yt-dlp recognises."""
    target = DATA / ("ffmpeg.exe" if WINDOWS else "ffmpeg")
    with _ffmpeg_lock:
        if not target.exists():
            import imageio_ffmpeg
            temp = target.with_suffix(".part")
            shutil.copy2(imageio_ffmpeg.get_ffmpeg_exe(), temp)
            os.replace(temp, target)
    return str(target)


_encoder = None


def video_encoder():
    """Use the NVIDIA graphics card to cut clips when possible, else the processor."""
    global _encoder
    if _encoder is None:
        gpu = ["-c:v", "h264_nvenc", "-preset", "p4", "-cq", "20", "-b:v", "0", "-pix_fmt", "yuv420p"]
        test = subprocess.run(
            [ffmpeg_path(), "-v", "error", "-f", "lavfi", "-i", "color=s=640x360:d=0.2", *gpu,
             "-f", "null", "-"], capture_output=True, stdin=subprocess.DEVNULL, creationflags=NO_WINDOW)
        _encoder = gpu if test.returncode == 0 else CPU_ENCODER
    return _encoder


def base_command():
    cmd = [python_exe(), "-m", "yt_dlp", "--ignore-config", "--no-playlist",
           "--playlist-items", "1", "--ffmpeg-location", ffmpeg_path()]
    # YouTube needs a JavaScript runtime; Deno is installed next to Python.
    python = Path(sys.executable)
    name = "deno.exe" if WINDOWS else "deno"
    for deno in (python.with_name(name), python.parent / "Scripts" / name):
        if deno.exists():
            cmd += ["--js-runtimes", f"deno:{deno}"]
            break
    return cmd


def update_tools():
    """Once a day, get the newest yt-dlp, because the video sites keep changing."""
    stamp = DATA / "updated.txt"
    if stamp.exists() and time.time() - stamp.stat().st_mtime < 86400:
        return
    try:
        run = subprocess.run(
            [python_exe(), "-m", "pip", "install", "-q", "-U", "--disable-pip-version-check",
             "--retries", "1", "--timeout", "8", "yt-dlp[default]", "deno"],
            capture_output=True, timeout=180, stdin=subprocess.DEVNULL, env=child_env(),
            creationflags=NO_WINDOW)
        if run.returncode == 0:
            stamp.touch()
    except (OSError, subprocess.TimeoutExpired):
        pass  # offline: carry on with the version already here


def version_numbers(text):
    return tuple(int(n) for n in re.findall(r"\d+", text))


def find_update():
    """Return the newest release if it is newer than this one, else None."""
    current = HERE / "version.txt"
    if not (INSTALLED and current.exists()):
        return None
    try:
        with urllib.request.urlopen(urllib.request.Request(
                LATEST_URL, headers={"User-Agent": "Kura"}), timeout=10) as r:
            release = json.load(r)
        if version_numbers(release["tag_name"]) <= version_numbers(current.read_text("utf-8")):
            return None
        asset = next(a for a in release["assets"] if a["name"] == "Kura-Setup.exe")
        url, digest = asset["browser_download_url"], asset["digest"]
        if url.startswith(SETUP_PREFIX) and digest.startswith("sha256:"):
            return {"url": url, "sha256": digest[7:]}
    except (OSError, ValueError, KeyError, TypeError, AttributeError, StopIteration):
        pass
    return None


def child_env():
    return {**os.environ, "PYTHONUTF8": "1", "PYTHONUNBUFFERED": "1"}


def site_of(url):
    try:
        parts = urlparse(url)
    except ValueError:
        return None
    host = (parts.hostname or "").lower()
    if parts.scheme not in ("http", "https"):
        return None
    for site, domains in SITES.items():
        if any(host == d or host.endswith("." + d) for d in domains):
            return site
    return None


def friendly_error(text):
    low = text.lower()
    rules = [
        (("drm",), "This video is copy-protected, so it can't be downloaded."),
        (("no video formats", "there is no video"), "There's no video in that post."),
        (("private",), "This video is private."),
        (("login required", "log in", "sign in", "cookies", "empty media response"),
         "The site wants you to be logged in for this one, so it can't be downloaded here."),
        (("getaddrinfo", "name resolution", "timed out", "unable to connect"),
         "Couldn't reach the site. Check your internet and try again."),
        (("429", "too many requests"), "The site is limiting you. Wait a while and try again."),
        (("unavailable", "not available", "404", "removed", "does not exist"),
         "That video isn't available. Check the link."),
        (("no space left",), "Your drive is full."),
    ]
    for needles, message in rules:
        if any(n in low for n in needles):
            return message
    errors = [l for l in text.splitlines() if l.startswith("ERROR:")]
    return errors[-1][7:260] if errors else "Something went wrong. Restart the app to update it, then try again."


def clock(seconds):
    seconds = int(seconds)
    h, m, s = seconds // 3600, seconds % 3600 // 60, seconds % 60
    return f"{h}h{m:02}m{s:02}s" if h else f"{m}m{s:02}s"


def image_data_url(path):
    kind = mimetypes.guess_type(str(path))[0] or "image/jpeg"
    return f"data:{kind};base64," + base64.b64encode(Path(path).read_bytes()).decode()


def fetch_thumbnail(url):
    """Fetched here because some sites block their images inside other pages."""
    if not url or not url.startswith(("http://", "https://")):
        return None
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=8) as r:
            kind = r.headers.get_content_type()
            if not kind.startswith("image/"):
                return None
            return f"data:{kind};base64," + base64.b64encode(r.read(8_000_000)).decode()
    except Exception:
        return None


def kill_tree(proc):
    if proc.poll() is not None:
        return
    if WINDOWS:
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                       capture_output=True, creationflags=NO_WINDOW)
    else:
        import signal
        os.killpg(proc.pid, signal.SIGKILL)


def read_lines(stream):
    """Yield lines ending in \\n or \\r (FFmpeg redraws its progress with \\r)."""
    buffer = b""
    while chunk := stream.read1(4096):
        buffer += chunk
        *lines, buffer = re.split(rb"[\r\n]+", buffer)
        for line in lines:
            yield line.decode("utf-8", "replace")
    if buffer:
        yield buffer.decode("utf-8", "replace")


# ---------- what the window can call ----------

class Api:
    def __init__(self):
        DATA.mkdir(exist_ok=True)
        shutil.rmtree(DATA / "working", ignore_errors=True)
        self._window = None
        self._frame = None
        self._update = None
        self._jobs = {}
        self._procs = {}
        self._lock = threading.Lock()
        self._ready = threading.Event()  # set once the daily update is finished
        self._slots = threading.Semaphore(2)  # two downloads at once
        self._settings = {"folder": str(Path.home() / "Downloads"), "background": None}
        try:
            self._settings.update(json.loads(SETTINGS.read_text("utf-8")))
        except (OSError, ValueError):
            pass

    def check_update(self):
        self._update = find_update()
        return bool(self._update)

    def install_update(self):
        """Download the new version, check it arrived intact, then swap over to it."""
        if not self._update:
            return {"error": "There's no update right now."}
        if any(j["state"] in ("waiting", "running") for j in self.jobs()):
            return {"error": "Wait for your downloads to finish, then update."}
        setup = DATA / "Kura-Setup.exe"
        try:
            digest = hashlib.sha256()
            request = urllib.request.Request(self._update["url"], headers={"User-Agent": "Kura"})
            with urllib.request.urlopen(request, timeout=30) as r, open(setup, "wb") as f:
                while chunk := r.read(1 << 20):
                    f.write(chunk)
                    digest.update(chunk)
        except OSError:
            return {"error": "The update didn't download. Try again later."}
        if digest.hexdigest() != self._update["sha256"]:
            setup.unlink()
            return {"error": "The update was damaged, so it wasn't installed. Try again later."}
        subprocess.Popen([str(setup), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/CURRENTUSER", "/RELAUNCH=1"])
        self._window.destroy()
        return {}

    def _prepare(self):
        try:
            if INSTALLED:
                update_tools()
        finally:
            self._ready.set()

    def _save(self):
        SETTINGS.write_text(json.dumps(self._settings, indent=2), "utf-8")

    def get_settings(self):
        background = None
        name = self._settings.get("background")
        if name and (DATA / name).is_file():
            background = image_data_url(DATA / name)
        return {"folder": self._settings["folder"], "background": background, "buttons": WINDOWS}

    def window_minimize(self):
        if self._frame:
            self._frame.minimize()

    def window_maximize(self):
        return bool(self._frame and self._frame.toggle_maximize())

    def window_drag(self, edge):
        if self._frame and edge in ("move", "n", "s", "e", "w", "ne", "nw", "se", "sw"):
            return self._frame.drag(edge)
        return False

    def window_close(self):
        self._window.destroy()

    def choose_background(self):
        import webview
        picked = self._window.create_file_dialog(
            webview.FileDialog.OPEN,
            file_types=("Images (*.jpg;*.jpeg;*.png;*.webp;*.gif;*.bmp)",))
        if not picked:
            return None
        source = Path(picked[0])
        name = "background" + source.suffix.lower()
        if source.resolve() != (DATA / name).resolve():
            shutil.copyfile(source, DATA / name)
        self._settings["background"] = name
        self._save()
        return image_data_url(DATA / name)

    def reset_background(self):
        self._settings["background"] = None
        self._save()

    def choose_folder(self):
        import webview
        picked = self._window.create_file_dialog(
            webview.FileDialog.FOLDER, directory=self._settings["folder"])
        if picked:
            self._settings["folder"] = picked[0]
            self._save()
        return self._settings["folder"]

    def open_folder(self):
        folder = self._settings["folder"]
        Path(folder).mkdir(parents=True, exist_ok=True)
        if WINDOWS:
            os.startfile(folder)
        else:
            subprocess.Popen(["xdg-open", folder])

    def lookup(self, url):
        url = (url or "").strip()
        site = site_of(url)
        if not site:
            return {"error": "Paste a YouTube, Twitch, TikTok, Instagram or X link."}
        self._ready.wait(200)
        for way in X_WAYS if site == "x" else (None,):
            extra = ["--extractor-args", f"twitter:api={way}"] if way else []
            try:
                run = subprocess.run(base_command() + extra + ["-J", "--", url],
                                     capture_output=True, timeout=120, env=child_env(),
                                     stdin=subprocess.DEVNULL, creationflags=NO_WINDOW)
            except subprocess.TimeoutExpired:
                return {"error": "The site took too long to answer. Try again."}
            try:
                info = json.loads(run.stdout)
                while info.get("_type") == "playlist":
                    info = info["entries"][0]
                break
            except (ValueError, KeyError, IndexError, TypeError, AttributeError):
                info = None
        if info is None:
            text = run.stderr.decode("utf-8", "replace")
            if site == "x" and ("403" in text or "forbidden" in text.lower()):
                return {"error": "X wouldn't let Kura see this post. It may be private, marked sensitive or deleted."}
            return {"error": friendly_error(text)}
        if info.get("is_live"):
            return {"error": "That's live right now. Try again when the stream has ended."}
        return {
            "url": url, "site": site, "way": way,
            "title": info.get("title") or "Untitled",
            "by": info.get("uploader") or info.get("channel") or "",
            "duration": info.get("duration"),
            "thumb": fetch_thumbnail(info.get("thumbnail")),
        }

    def download(self, req):
        url = (req.get("url") or "").strip()
        if not site_of(url):
            return {"error": "That link isn't from one of the five sites."}
        kind = "mp3" if req.get("kind") == "mp3" else "mp4"
        quality = req.get("quality") if req.get("quality") in QUALITIES else "best"
        clip = None
        if req.get("clip"):
            start, end = (float(x) for x in req["clip"])
            if not 0 <= start < end:
                return {"error": "The end time has to be after the start time."}
            clip = (start, end)
        try:
            whole = bool(clip) and 0 < float(req.get("duration") or 0) <= FULL_FETCH_LIMIT
        except (TypeError, ValueError):
            whole = False
        way = req.get("way") if req.get("way") in X_WAYS else None
        job_id = uuid.uuid4().hex
        self._jobs[job_id] = {
            "id": job_id, "title": str(req.get("title") or "Video"), "kind": kind,
            "clip": clip, "cut_after": whole, "way": way, "state": "waiting", "percent": 0, "note": "Waiting",
        }
        threading.Thread(target=self._run, args=(job_id, url, quality), daemon=True).start()
        return {"id": job_id}

    def jobs(self):
        return [dict(j) for j in list(self._jobs.values())]

    def cancel(self, job_id):
        with self._lock:
            job = self._jobs.get(job_id)
            if not job or job["state"] not in ("waiting", "running"):
                return
            job.update(state="cancelled", note="Cancelled")
            proc = self._procs.get(job_id)
        if proc:
            kill_tree(proc)

    def _shutdown(self):
        for job_id in list(self._jobs):
            self.cancel(job_id)

    def _command(self, job, url, quality):
        suffix = ""
        if job["clip"]:
            suffix = " (clip {}-{})".format(*(clock(t) for t in job["clip"]))
        name = "%(title).120B [%(id)s]" + suffix + ".%(ext)s"
        cmd = base_command() + [
            "--newline", "--no-quiet", "--progress", "--no-mtime", "--windows-filenames",
            "--progress-template",
            "download:@@%(progress.downloaded_bytes)s|%(progress.total_bytes)s"
            "|%(progress.total_bytes_estimate)s|%(progress._speed_str)s|%(progress._eta_str)s",
            "--concurrent-fragments", "8",
            *(["--extractor-args", f"twitter:api={job['way']}"] if job.get("way") else []),
            "-P", str(DATA / "working" / job["id"]), "-o", name,
        ]
        if job["kind"] == "mp3":
            cmd += ["-f", "ba/b", "-x", "--audio-format", "mp3", "--audio-quality", "0"]
        else:
            res = "res" if quality == "best" else f"res:{quality}"
            cmd += ["-f", "bv*+ba/b", "-S", f"{res},vcodec:h264,acodec:m4a",
                    "--merge-output-format", "mp4", "--remux-video", "mp4"]
        if not job["clip"] or job["cut_after"]:
            # Split YouTube files into pieces so several download at the same time.
            cmd += ["--extractor-args", "youtube:formats=dashy"]
        else:
            start, end = job["clip"]
            if job["kind"] == "mp4":
                cmd += ["--downloader-args", "ffmpeg_o:" + " ".join(video_encoder())]
            cmd += ["--download-sections", f"*{start:.3f}-{end:.3f}", "--force-keyframes-at-cuts"]
        return cmd + ["--", url]

    def _run(self, job_id, url, quality):
        job = self._jobs[job_id]
        work = DATA / "working" / job_id  # own folder, so downloads never clash
        with self._slots:
            try:
                code, tail = self._step(job, self._command(job, url, quality), "Starting")
                if code == 0 and job["cut_after"]:
                    code, tail = self._cut(job, work)
                if code == 0 and job["state"] != "cancelled":
                    self._deliver(work)
                with self._lock:
                    if job["state"] == "cancelled":
                        return
                    if code == 0:
                        job.update(state="done", percent=100, note="Saved")
                    else:
                        job.update(state="failed", note=friendly_error("\n".join(tail)))
            except Exception as exc:
                with self._lock:
                    if job["state"] != "cancelled":
                        job.update(state="failed", note=str(exc)[:250])
            finally:
                self._procs.pop(job_id, None)
                shutil.rmtree(work, ignore_errors=True)

    def _step(self, job, cmd, note):
        with self._lock:
            if job["state"] == "cancelled":
                return 1, []
            proc = subprocess.Popen(
                cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, env=child_env(),
                creationflags=NO_WINDOW, start_new_session=not WINDOWS)
            self._procs[job["id"]] = proc
            job.update(state="running", note=note)
        tail = self._follow(job, proc)
        return proc.wait(), tail

    def _cut(self, job, work):
        source = next(f for f in work.iterdir() if f.suffix == "." + job["kind"])
        full = work / ("full" + source.suffix)
        source.rename(full)
        start, end = job["clip"]
        cmd = [ffmpeg_path(), "-y", "-hide_banner", "-ss", f"{start:.3f}", "-i", str(full),
               "-t", f"{end - start:.3f}"]
        if job["kind"] == "mp3":
            options = [["-c", "copy"]]
        else:
            options = [video_encoder() + ["-c:a", "aac", "-b:a", "192k"]]
            if video_encoder() is not CPU_ENCODER:
                options.append(CPU_ENCODER + ["-c:a", "aac", "-b:a", "192k"])
        for option in options:
            code, tail = self._step(job, cmd + option + [str(source)], "Cutting your clip")
            if code == 0 or job["state"] == "cancelled":
                break
        if code == 0:
            full.unlink()
        return code, tail

    def _deliver(self, work):
        """Move finished files to the save folder without overwriting anything."""
        folder = Path(self._settings["folder"])
        folder.mkdir(parents=True, exist_ok=True)
        for file in work.iterdir():
            target, n = folder / file.name, 2
            while target.exists():
                target, n = folder / f"{file.stem} ({n}){file.suffix}", n + 1
            shutil.move(file, target)

    def _follow(self, job, proc):
        tail, parts, part = [], 1, 0
        length = job["clip"][1] - job["clip"][0] if job["clip"] else None

        def show(**changes):
            if job["state"] == "running":
                job.update(changes)

        for line in read_lines(proc.stdout):
            if line.startswith("@@"):
                got, total, guess, speed, eta = (line[2:].split("|") + [""] * 5)[:5]
                total = total if total not in ("NA", "None", "") else guess
                try:
                    share = min(float(got) / float(total), 1)
                except (ValueError, ZeroDivisionError):
                    continue
                percent = (part + share) / parts * 100
                note = " · ".join(x for x in (speed.strip(), eta.strip() and eta.strip() + " left")
                                  if x and "Unknown" not in x and "NA" not in x)
                show(percent=max(job["percent"], min(percent, 99)), note=note or "Downloading")
                if share == 1 and part < parts - 1:
                    part += 1
                continue
            if length and (m := re.search(r"time=(\d+):(\d+):(\d+\.?\d*)", line)):
                done = int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3])
                show(percent=max(job["percent"], min(done / length * 100, 99)), note="Cutting your clip")
                continue
            tail = (tail + [line])[-40:]
            if m := re.search(r"Downloading \d+ format\(s\): (\S+)", line):
                parts = m[1].count("+") + 1
            elif line.startswith("[ExtractAudio]"):
                show(note="Making the MP3")
            elif line.startswith(("[Merger]", "[VideoRemuxer]")):
                show(note="Finishing up")
        return tail


def main():
    import webview
    if WINDOWS:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Feralki.Kura")
        ctypes.windll.kernel32.CreateMutexW(None, False, "KuraIsOpen")  # the installer waits for this
    api = Api()
    threading.Thread(target=api._prepare, daemon=True).start()
    window = webview.create_window(
        "Kura", str(HERE / "ui" / "index.html"), js_api=api,
        width=1280, height=820, min_size=MIN_SIZE, background_color="#000000",
        frameless=WINDOWS, easy_drag=False)
    api._window = window
    if WINDOWS:
        def attach():
            from winframe import Frame
            api._frame = Frame(window.native.Handle.ToInt64(), MIN_SIZE)
        window.events.shown += attach
    window.events.closed += api._shutdown
    webview.start(icon=str(HERE / "app.ico"))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        DATA.mkdir(exist_ok=True)
        (DATA / "error.log").write_text(traceback.format_exc(), "utf-8")
        if WINDOWS:
            import ctypes
            ctypes.windll.user32.MessageBoxW(
                0, "The app couldn't start. Details are in data\\error.log", "Kura", 0x10)
        raise
