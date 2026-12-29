"""A stand-in for the `ollama` program: `fake_ollama.py serve` answers the few
API calls the game makes. Standard library only."""
import json
import os
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

STATE = os.environ.get("FAKE_OLLAMA_STATE", "/tmp/fake-ollama-state.json")
SLOW = float(os.environ.get("FAKE_OLLAMA_SLOW", "0"))
GPU_FILE = os.environ.get("FAKE_OLLAMA_GPU_FILE", "")      # a file holding the share of a model that fits on the card
SIZE = 20 * 1024 ** 3


def gpu_share() -> float:
    try:
        return float(open(GPU_FILE).read().strip())
    except (OSError, ValueError):
        return 1.0


def load():
    try:
        return json.load(open(STATE))
    except (OSError, ValueError):
        return {"models": [], "created": [], "unloads": [], "loaded": {},
                "env_ctx": os.environ.get("OLLAMA_CONTEXT_LENGTH", "")}


def save(st):
    json.dump(st, open(STATE, "w"))


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def body(self):
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n) or b"{}")

    def send_json(self, data, code=200):
        raw = json.dumps(data).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def chunked(self, kind):
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Transfer-Encoding", "chunked")
        self.end_headers()

    def chunk(self, text):
        raw = text.encode()
        self.wfile.write(b"%x\r\n%s\r\n" % (len(raw), raw))
        self.wfile.flush()

    def do_GET(self):
        st = load()
        if self.path == "/api/version":
            self.send_json({"version": "0.0-fake"})
        elif self.path == "/api/ps":
            self.send_json({"models": [{"name": n, "model": n, "size": SIZE, "size_vram": v}
                                       for n, v in st.get("loaded", {}).items()]})
        elif self.path == "/api/tags":
            self.send_json({"models": [{"name": m} for m in st["models"]]})
        elif self.path == "/v1/models":
            self.send_json({"object": "list", "data": [{"id": m} for m in st["models"]]})
        else:
            self.send_json({"error": "not found"}, 404)

    def do_POST(self):
        st, req = load(), self.body()
        if self.path == "/api/pull":
            tag = req.get("model", "")
            self.chunked("application/x-ndjson")
            self.chunk(json.dumps({"status": "pulling manifest"}) + "\n")
            if "missing" in tag:
                self.chunk(json.dumps({"error": "pull model manifest: file does not exist"}) + "\n")
            else:
                total = 4_000_000_000
                for i in range(1, 9):
                    time.sleep(SLOW)
                    self.chunk(json.dumps({"status": "pulling abc", "digest": "sha256:abc", "total": total,
                                           "completed": total * i // 8}) + "\n")
                st["models"].append(tag)
                save(st)
                self.chunk(json.dumps({"status": "success"}) + "\n")
            self.chunk("")
        elif self.path == "/api/create":
            if os.environ.get("FAKE_OLLAMA_NO_CREATE"):
                return self.send_json({"error": "unsupported"}, 400)
            st["created"].append(req)
            name = req["model"] + ":latest"
            if name not in st["models"]:
                st["models"].append(name)
            save(st)
            self.send_json({"status": "success"})
        elif self.path == "/api/generate":
            loaded = st.setdefault("loaded", {})
            if req.get("keep_alive") == 0:
                st["unloads"].append(req)
                loaded.pop(req.get("model", ""), None)
            else:                                           # an empty request loads the model
                loaded[req.get("model", "")] = int(SIZE * gpu_share())
            save(st)
            self.send_json({"done": True})
        elif self.path == "/v1/chat/completions":
            name = req.get("model", "")
            if name not in st.setdefault("loaded", {}):     # chatting loads the model too
                st["loaded"][name] = int(SIZE * gpu_share())
                save(st)
            self.chunked("text/event-stream")
            base = req.get("model", "")
            msgs = req.get("messages") or []
            if msgs and msgs[-1].get("role") == "tool":     # after a roll, a line of story
                self.chunk("data: " + json.dumps({"choices": [{"index": 0, "delta": {"content": "The die settles and the room waits. What do you do?"}}]}) + "\n\n")
                self.chunk("data: " + json.dumps({"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]}) + "\n\n")
                self.chunk("data: [DONE]\n\n")
                self.chunk("")
                return
            if base.startswith("partyofone-dm") and st["created"]:
                base = st["created"][-1].get("from", "")
            if "notools" in base:
                delta = {"content": "You rolled a 12."}
            else:
                delta = {"tool_calls": [{"index": 0, "id": "call_1", "type": "function",
                                         "function": {"name": "roll_dice", "arguments": "{\"expression\": \"1d20\"}"}}]}
            self.chunk("data: " + json.dumps({"choices": [{"index": 0, "delta": delta}]}) + "\n\n")
            self.chunk("data: " + json.dumps({"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]}) + "\n\n")
            self.chunk("data: [DONE]\n\n")
            self.chunk("")
        else:
            self.send_json({"error": "not found"}, 404)


if __name__ == "__main__":
    if sys.argv[1:2] != ["serve"]:
        raise SystemExit("fake ollama only knows: serve")
    host, _, port = os.environ.get("OLLAMA_HOST", "127.0.0.1:11434").partition(":")
    st = load()
    st["env_ctx"] = os.environ.get("OLLAMA_CONTEXT_LENGTH", "")
    save(st)
    ThreadingHTTPServer((host, int(port or 11434)), H).serve_forever()
