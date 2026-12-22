"""Listens on this computer for the Firefox extension. Nothing outside this computer can reach it, and a request without
the key is refused, so a website open in your browser can't ask it for your details."""

import hmac
import json
import secrets
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from config.settings import PROJECT_DIR
from runtime import run_log

HOST, PORT = "127.0.0.1", 47653   # the same as in firefox_extension/background.js
KEY_FILE = PROJECT_DIR / "data" / "autofill_key.txt"
MOST_BYTES = 2_000_000


def load_key(file: Path = KEY_FILE) -> str:
    """The key the extension must send. Made on first use; delete the file to get a new one."""
    try:
        key = file.read_text(encoding="utf-8").strip()
    except OSError:
        key = ""
    if len(key) < 20:
        key = secrets.token_urlsafe(24)
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(key, encoding="utf-8")
    return key


class Handler(BaseHTTPRequestHandler):
    timeout = 15
    server_version, sys_version = "Hanapply", ""

    def log_message(self, *_args) -> None:
        pass

    def _reply(self, code: int, body: dict) -> None:
        data = json.dumps(body).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _refused(self) -> bool:
        """True (and answered) for anything that isn't the extension with the right key."""
        port = self.server.server_address[1]
        website = (self.headers.get("Origin") or "").lower().startswith(("http:", "https:"))
        key = (self.headers.get("X-Autofill-Key") or "").encode("utf-8")
        if website or self.headers.get("Host") != f"{HOST}:{port}" or not hmac.compare_digest(key, self.server.key.encode("utf-8")):
            self._reply(403, dict(error="The key is not right."))
            return True
        return False

    def do_GET(self) -> None:
        if self._refused():
            return
        if self.path != "/status":
            return self._reply(404, dict(error="There is nothing here."))
        self._reply(200, dict(app="hanapply", profile=self.server.profile))

    def do_POST(self) -> None:
        if self._refused():
            return
        route = self.server.routes.get(self.path)
        if route is None:
            return self._reply(404, dict(error="There is nothing here."))
        try:
            length = int(self.headers.get("Content-Length") or 0)
            if not 0 < length <= MOST_BYTES:
                return self._reply(413, dict(error="The form is too large to read."))
            asked = json.loads(self.rfile.read(length))
            if not isinstance(asked, dict):
                raise ValueError("not an object")
            with self.server.one_at_a_time:
                answer = route(asked)
        except ValueError as e:
            return self._reply(400, dict(error=f"The helper couldn't use what the page sent ({e})."))
        except Exception as e:   # keep listening; the extension shows it
            run_log.log("ERROR", "autofill", error=type(e).__name__, message=str(e)[:300])
            return self._reply(500, dict(error=f"The helper had a problem: {type(e).__name__}: {str(e)[:200]}"))
        self._reply(200, answer)


class Helper(ThreadingHTTPServer):
    """routes: {path: function(request) -> reply}, called one at a time."""
    daemon_threads = True
    allow_reuse_address = False   # on Windows it would let a second program listen on the same port

    def __init__(self, routes: dict, profile: str, key: str, port: int = PORT):
        self.routes, self.profile, self.key = routes, profile, key
        self.one_at_a_time = threading.Lock()
        super().__init__((HOST, port), Handler)

    def server_bind(self) -> None:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()
