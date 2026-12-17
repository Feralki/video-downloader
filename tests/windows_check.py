"""Opens the installed app on Windows and uses it like a person would.

Run with the installed Python: runtime\\python.exe windows_check.py <install folder> <output folder>
"""
import ctypes
import http.server
import os
import re
import subprocess
import sys
import threading
import time
import traceback
from pathlib import Path

folder, out = Path(sys.argv[1]), Path(sys.argv[2])
out.mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(folder))
import app  # noqa: E402
import webview  # noqa: E402

user32 = ctypes.windll.user32
failed = []


def check(name, good, detail=""):
    print("PASS" if good else "FAIL", name, detail, flush=True)
    if not good:
        failed.append(name)


def wait_for(test, seconds=30):
    end = time.time() + seconds
    while time.time() < end:
        if value := test():
            return value
        time.sleep(0.2)
    return None


def mouse_drag(x, y, dx, dy):
    user32.SetCursorPos(x, y)
    time.sleep(0.3)
    user32.mouse_event(2, 0, 0, 0, 0)
    time.sleep(0.5)
    for step in range(1, 11):
        user32.SetCursorPos(x + dx * step // 10, y + dy * step // 10)
        time.sleep(0.03)
    time.sleep(0.2)
    user32.mouse_event(4, 0, 0, 0, 0)
    time.sleep(0.5)


def picture(name):
    subprocess.run([app.ffmpeg_path(), "-y", "-v", "error", "-f", "gdigrab", "-i", "desktop",
                    "-frames:v", "1", str(out / name)], timeout=60)


def use_app(window, api):
    js = window.evaluate_js
    check("page loads", wait_for(lambda: js("document.getElementById('folder').textContent")))
    frame = wait_for(lambda: api._frame)
    check("own window frame", frame)
    style = user32.GetWindowLongW(frame.hwnd, -16)
    check("no Windows title bar", style & 0x00C00000 != 0x00C00000, hex(style & 0xFFFFFFFF))
    check("buttons shown", js("!document.getElementById('win').hidden"))
    time.sleep(2)
    picture("1-open.png")

    l, t, r, b = frame._rect()
    mouse_drag((l + r) // 2 + 100, t + 25, -60, 20)
    moved = frame._rect()
    check("drag moves it", moved == (l - 60, t + 20, r - 60, b + 20), f"{(l, t, r, b)} -> {moved}")
    frame._place((30, 20, 1000, 700))  # the test screen is small, so keep the corner on it
    time.sleep(0.5)
    l, t, r, b = frame._rect()
    mouse_drag(r - 4, b - 4, -40, -30)
    check("corner resizes it", frame._rect() == (l, t, r - 40, b - 30), str(frame._rect()))
    before = frame._rect()
    js("document.getElementById('wMax').click()")
    time.sleep(1)
    check("maximise", frame.normal and frame._rect() != before, str(frame._rect()))
    js("document.getElementById('wMax').click()")
    time.sleep(1)
    check("restore", frame._rect() == before)
    js("document.getElementById('wMin').click()")
    time.sleep(1)
    check("minimise", user32.IsIconic(frame.hwnd))
    user32.ShowWindow(frame.hwnd, 9)

    check("update finishes", api._ready.wait(200))
    web = out / "web"
    web.mkdir(exist_ok=True)
    subprocess.run([app.ffmpeg_path(), "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=640x360:d=30",
                    "-f", "lavfi", "-i", "sine=d=30", "-c:v", "libx264", "-c:a", "aac", "-movflags", "+faststart",
                    str(web / "demo.mp4")], check=True)

    class Quiet(http.server.BaseHTTPRequestHandler):
        """A file server that can send part of a file, like real video sites do."""
        def log_message(self, *args):
            pass

        def do_GET(self):
            data = (web / "demo.mp4").read_bytes()
            first, last, size = 0, len(data) - 1, len(data)
            if asked := re.match(r"bytes=(\d+)-(\d*)", self.headers.get("Range", "")):
                first = int(asked[1])
                last = min(int(asked[2] or last), last)
                self.send_response(206)
                self.send_header("Content-Range", f"bytes {first}-{last}/{size}")
            else:
                self.send_response(200)
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Type", "video/mp4")
            self.send_header("Content-Length", str(last - first + 1))
            self.end_headers()
            try:
                self.wfile.write(data[first:last + 1])
            except ConnectionError:
                pass
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Quiet)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    app.SITES["youtube"] += ("127.0.0.1",)
    api._settings["folder"] = str(out / "saved")
    url = f"http://127.0.0.1:{server.server_port}/demo.mp4"
    for extra in ({"kind": "mp4"}, {"kind": "mp3"}, {"kind": "mp4", "clip": [5, 9], "duration": 30},
                  {"kind": "mp4", "clip": [5, 9], "duration": 99999}):
        api.download({"url": url, "title": "Test video", **extra})
    wait_for(lambda: all(j["state"] not in ("waiting", "running") for j in api.jobs()), 180)
    for job in api.jobs():
        check(f"download {job['kind']} {job['clip']} cut_after={job['cut_after']}", job["state"] == "done", job["note"])
    check("files saved", len(list((out / "saved").iterdir())) == 4)
    picture("2-after.png")

    # Sites often block build machines, so this one is only reported.
    for link in ("https://www.youtube.com/watch?v=jNQXAC9IVRw",):
        started = time.time()
        info = api.lookup(link)
        print("INFO real site:", link, info.get("title") or info.get("error"), f"{time.time() - started:.1f}s", flush=True)

    js("setTimeout(() => document.getElementById('wClose').click(), 100)")


def runner():
    try:
        window = wait_for(lambda: webview.windows and webview.windows[0], 60)
        window.events.loaded.wait(60)
        api = window._js_api
        use_app(window, api)
        time.sleep(15)
        failed.append("close button")
    except Exception:
        traceback.print_exc()
        failed.append("crashed")
    print("FAILED:", failed, flush=True)
    os._exit(1)


threading.Thread(target=runner, daemon=True).start()
app.main()
print("PASS close button")
print("FAILED:" if failed else "ALL GOOD", failed or "", flush=True)
os._exit(1 if failed else 0)
