"""Serve the test pages over HTTP on 127.0.0.1.

Why this module exists:
    The browser tests load pages written for them, from a real HTTP origin,
    without reaching the network. Two servers on two ports give two origins.
"""

from __future__ import annotations

import email.policy
import functools
import hashlib
import threading
import time
from email.parser import BytesParser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import TracebackType
from typing import Any
from urllib.parse import parse_qs

PAGES_DIR = Path(__file__).resolve().parent / "pages"


SLOW_FILE = "/slow.bin"
SLOW_FILE_SIZE = 20000
SLOW_FILE_PAUSE_S = 1.5
# A download still running well after the settle wait of a click: its second half arrives four seconds later.
SLOWER_FILE = "/slower.bin"
SLOWER_FILE_PAUSE_S = 4.0
# A file whose response begins a moment after the click, far longer than a
# round trip to the browser and far shorter than the wait for a download to begin.
LATE_FILE = "/late.bin"
LATE_FILE_BODY = b"late file\n"
LATE_FILE_DELAY_S = 0.2


RECEIVE = "/receive"
# What a site answers to a send: ``POST /answer/<case>``. A status code, a connection cut without a word, or nothing at all.
# Each answer carries planted words in its body, a header and the address it redirects to: nothing of them may reach a result.
ANSWER = "/answer/"
ANSWER_CODES = {"ok": 200, "moved": 302, "refused": 403, "broken": 500}
ANSWER_SILENCE_S = 8.0
PLANTED_BODY = "planted-body-5c1e"
PLANTED_HEADER = "planted-header-9ab4"
PLANTED_QUERY = "planted-query-37fd"


def _received_file(content_type: str, body: bytes) -> tuple[str, bytes] | None:
    """The first file part of a multipart form: its name and its bytes; ``None`` when the form carried no file."""
    message = BytesParser(policy=email.policy.HTTP).parsebytes(b"Content-Type: " + content_type.encode() + b"\r\n\r\n" + body)
    for part in message.iter_parts():
        name = part.get_filename()
        if name:
            return name, part.get_payload(decode=True) or b""
    return None


class _QuietHandler(SimpleHTTPRequestHandler):
    def do_POST(self) -> None:  # noqa: N802 - name fixed by the base class
        """Receive a multipart form and answer a page that says what file arrived; the server keeps what it received."""
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length)
        if self.path.startswith("/redirect?"):
            # The same write is sent on, method and body kept, to the address given.
            query = parse_qs(self.path.partition("?")[2])
            self.server.posts.append((self.path, body))  # type: ignore[attr-defined]
            self.send_response(int(query.get("code", ["307"])[0]))
            self.send_header("Location", query["to"][0])
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if self.path.startswith(ANSWER):
            self._answer(body)
            return
        file = _received_file(self.headers.get("Content-Type", ""), body) if self.path == RECEIVE else None
        received = getattr(self.server, "received", None)
        if received is not None:
            received.append(file)
        posts = getattr(self.server, "posts", None)
        if posts is not None:
            posts.append((self.path, body))
        if file is None:
            text = "no file"
        else:
            text = f"file {file[0]} {len(file[1])} bytes {hashlib.sha256(file[1]).hexdigest()}"
        page = f'<!doctype html><meta charset="utf-8"><title>Received</title><p id="received">{text}</p>'.encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(page)))
        self.end_headers()
        self.wfile.write(page)

    def _answer(self, body: bytes) -> None:
        """Answer one send the way its path says, after noting that it arrived."""
        posts = getattr(self.server, "posts", None)
        if posts is not None:
            posts.append((self.path, body))
        case = self.path[len(ANSWER):].split("?")[0]
        if case in ("cut", "silent"):
            if case == "silent":
                time.sleep(ANSWER_SILENCE_S)
            self.close_connection = True
            return
        text = PLANTED_BODY.encode()
        self.send_response(ANSWER_CODES.get(case, 200))
        self.send_header("X-Planted", PLANTED_HEADER)
        self.send_header("Access-Control-Allow-Origin", "*")
        if case == "moved":
            self.send_header("Location", f"/neutral.html?token={PLANTED_QUERY}")
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(text)))
        self.end_headers()
        self.wfile.write(text)

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002 - signature of the base class
        pass

    def do_GET(self) -> None:  # noqa: N802 - name fixed by the base class
        requests = getattr(self.server, "requests", None)
        if requests is not None:
            requests.append((self.headers.get("Host", ""), self.path))
        if self.path == LATE_FILE:
            time.sleep(LATE_FILE_DELAY_S)
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Disposition", 'attachment; filename="late.bin"')
            self.send_header("Content-Length", str(len(LATE_FILE_BODY)))
            self.end_headers()
            self.wfile.write(LATE_FILE_BODY)
            return
        if self.path not in (SLOW_FILE, SLOWER_FILE):
            super().do_GET()
            return
        # A download that is still running a moment after the click that started it.
        half = SLOW_FILE_SIZE // 2
        pause = SLOW_FILE_PAUSE_S if self.path == SLOW_FILE else SLOWER_FILE_PAUSE_S
        self.send_response(200)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Content-Disposition", f'attachment; filename="{self.path[1:]}"')
        self.send_header("Content-Length", str(SLOW_FILE_SIZE))
        self.end_headers()
        try:
            self.wfile.write(b"a" * half)
            self.wfile.flush()
            time.sleep(pause)
            self.wfile.write(b"b" * (SLOW_FILE_SIZE - half))
        except (BrokenPipeError, ConnectionResetError):
            pass


class PageServer:
    def __init__(self, directory: Path = PAGES_DIR, *, host: str = "127.0.0.1") -> None:
        self._directory = directory
        self._host = host
        self._httpd: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    def start(self) -> PageServer:
        handler = functools.partial(_QuietHandler, directory=str(self._directory))
        self._httpd = ThreadingHTTPServer((self._host, 0), handler)
        # What the forms posted to /receive, one entry per post: the (name, bytes) of the file, or ``None``.
        self._httpd.received = []  # type: ignore[attr-defined]
        # Every POST, whatever it carries: its path and its body, to see what a page managed to send.
        self._httpd.posts = []  # type: ignore[attr-defined]
        # Every GET: the host name the browser asked for and the path, to see which site a navigation reached.
        self._httpd.requests = []  # type: ignore[attr-defined]
        self._thread = threading.Thread(target=self._httpd.serve_forever, daemon=True)
        self._thread.start()
        return self

    def stop(self) -> None:
        if self._httpd is not None:
            self._httpd.shutdown()
            self._httpd.server_close()
        if self._thread is not None:
            self._thread.join(timeout=5)

    @property
    def port(self) -> int:
        assert self._httpd is not None
        return self._httpd.server_address[1]

    @property
    def received(self) -> list[tuple[str, bytes] | None]:
        assert self._httpd is not None
        return self._httpd.received  # type: ignore[attr-defined,no-any-return]

    @property
    def posts(self) -> list[tuple[str, bytes]]:
        assert self._httpd is not None
        return self._httpd.posts  # type: ignore[attr-defined,no-any-return]

    @property
    def requests(self) -> list[tuple[str, str]]:
        assert self._httpd is not None
        return self._httpd.requests  # type: ignore[attr-defined,no-any-return]

    def asked_by(self, host_prefix: str) -> list[str]:
        """The paths asked for under a host name that begins with ``host_prefix``."""
        return [path for host, path in self.requests if host.startswith(host_prefix)]

    def posted(self, name: str) -> int:
        """How many POSTs arrived at ``/write?e=<name>``."""
        return len([path for path, _body in self.posts if path == f"/write?e={name}"])

    @property
    def origin(self) -> str:
        return f"http://{self._host}:{self.port}"

    def url(self, name: str) -> str:
        return f"{self.origin}/{name}"

    def __enter__(self) -> PageServer:
        return self.start()

    def __exit__(
        self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None
    ) -> None:
        self.stop()
