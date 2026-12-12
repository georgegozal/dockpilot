"""A tiny in-process stand-in for the Docker daemon's HTTP API.

Only for testing ``SdkRawAdapter``: the real Docker SDK talks HTTP to it, so
the adapter's SDK wiring and error mapping run for real, with no daemon.
"""

from __future__ import annotations

import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

API_VERSION = "1.45"


class FakeDockerServer:
    """Answers each ``(method, path)`` with a canned ``(status, JSON body)``.

    Paths are given without the ``/v1.45`` prefix, e.g.
    ``server.answer("POST", "/containers/abc/start", 204)``. Unanswered
    requests get 404. A ``bytes`` payload is streamed as is, chunked
    line by line. ``requests`` records ``(method, path, query, body)``.
    """

    def __init__(self):
        self.answers: dict[tuple[str, str], tuple[int, object]] = {
            ("GET", "/version"): (200, {"ApiVersion": API_VERSION, "Version": "27.0.0"}),
        }
        self.requests: list[tuple[str, str, str, object]] = []
        server = self

        class Handler(BaseHTTPRequestHandler):
            def _handle(self):
                path, _, query = self.path.partition("?")
                path = re.sub(r"^/v[\d.]+", "", path)
                length = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(length) if length else b""
                body = json.loads(raw) if raw else None
                server.requests.append((self.command, path, query, body))
                status, payload = server.answers.get(
                    (self.command, path), (404, {"message": f"page not found: {path}"}))
                if isinstance(payload, bytes):
                    self._send_chunked(status, payload)
                    return
                data = b"" if payload is None else json.dumps(payload).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def _send_chunked(self, status, payload):
                """One chunk per line, as Docker streams pull progress."""
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Transfer-Encoding", "chunked")
                self.end_headers()
                for line in payload.splitlines(keepends=True):
                    self.wfile.write(b"%x\r\n%s\r\n" % (len(line), line))
                self.wfile.write(b"0\r\n\r\n")

            do_GET = do_POST = do_DELETE = _handle

            def log_message(self, *args):
                pass

        self._httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.base_url = f"tcp://127.0.0.1:{self._httpd.server_address[1]}"
        self._thread = threading.Thread(target=self._httpd.serve_forever,
                                        kwargs={"poll_interval": 0.01}, daemon=True)

    def answer(self, method: str, path: str, status: int, payload: object = None) -> None:
        self.answers[(method, path)] = (status, payload)

    def calls_to(self, method: str, path: str) -> list[tuple[str, object]]:
        """``(query, body)`` of every request made to ``method path``."""
        return [(q, b) for m, p, q, b in self.requests if (m, p) == (method, path)]

    def __enter__(self):
        self._thread.start()
        return self

    def __exit__(self, *exc):
        self._httpd.shutdown()
        self._httpd.server_close()
