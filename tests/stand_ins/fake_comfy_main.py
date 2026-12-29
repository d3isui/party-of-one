"""A stand-in for ComfyUI's main.py: the same few HTTP calls, a one-pixel painting.
Standard library only, so any Python can run it."""
import argparse
import base64
import json
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==")
JOBS = {}


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def send(self, raw, kind="application/json", code=200):
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        path = urlsplit(self.path).path
        if path == "/system_stats":
            self.send(json.dumps({"devices": [{"name": "Stand-in Radeon RX 7900 XTX"}]}).encode())
        elif path.startswith("/history/"):
            pid = path.rsplit("/", 1)[1]
            self.send(json.dumps({pid: {"status": {"status_str": "success", "completed": True},
                                        "outputs": {"9": {"images": [{"filename": "x.png", "subfolder": "", "type": "output"}]}}}}
                                 if pid in JOBS else {}).encode())
        elif path == "/view":
            self.send(PNG, "image/png")
        else:
            self.send(b"{}", code=404)

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        self.rfile.read(n)
        path = urlsplit(self.path).path
        if path == "/prompt":
            pid = uuid.uuid4().hex
            JOBS[pid] = True
            self.send(json.dumps({"prompt_id": pid}).encode())
        elif path == "/free":
            self.send(b"{}")
        else:
            self.send(b"{}", code=404)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--listen", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8188)
    a = ap.parse_args()
    print("stand-in ComfyUI on", a.port, flush=True)
    ThreadingHTTPServer((a.listen, a.port), H).serve_forever()
