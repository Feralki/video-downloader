"""Pretends this copy is old, then updates it from a local copy of the installer."""
import hashlib
import http.server
import json
import os
import sys
import threading
import time
from pathlib import Path

folder, setup = Path(sys.argv[1]), Path(sys.argv[2]).resolve()
sys.path.insert(0, str(folder))
import app  # noqa: E402
import webview  # noqa: E402

content = setup.read_bytes()
good = hashlib.sha256(content).hexdigest()
answer = {"digest": "0" * 64}


class Server(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        body = content
        if self.path == "/latest":
            body = json.dumps({"tag_name": "v9.9.9", "assets": [{
                "name": "Kura-Setup.exe", "digest": "sha256:" + answer["digest"],
                "browser_download_url": base + "setup"}]}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Server)
threading.Thread(target=server.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{server.server_port}/"
app.LATEST_URL, app.SETUP_PREFIX = base + "latest", base
(folder / "version.txt").write_text("0.0.1")
(folder / "data" / "keepme.txt").write_text("x")


def runner():
    try:
        while not webview.windows:
            time.sleep(0.2)
        window = webview.windows[0]
        window.events.loaded.wait(60)
        js, api = window.evaluate_js, window._js_api
        for _ in range(50):
            if js("!document.getElementById('update').hidden"):
                break
            time.sleep(0.3)
        else:
            raise AssertionError("no update button")
        print("PASS update button appears")
        assert "damaged" in api.install_update().get("error", ""), "damaged file accepted"
        print("PASS damaged update refused", flush=True)
        answer["digest"] = good
        assert api.check_update()
        js("setTimeout(() => document.getElementById('update').click(), 100)")
        time.sleep(40)
        raise AssertionError("did not close to update")
    except Exception as error:
        print("FAIL", error, flush=True)
        os._exit(1)


threading.Thread(target=runner, daemon=True).start()
app.main()
print("PASS closes to update", flush=True)
os._exit(0)
