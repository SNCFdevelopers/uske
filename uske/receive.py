"""An HTTP receiver of CloudEvents, for an adapter that `notify` posts to.

It takes the structured and batched content modes of the CloudEvents HTTP binding, which `notify`
uses, and hands the events to the adapter in order, one request at a time. A 2xx means the adapter
applied them; anything else makes `notify` keep them for the next screening.
"""

from __future__ import annotations

import hmac
import json
import sys
import threading
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

STRUCTURED = "application/cloudevents+json"
BATCH = "application/cloudevents-batch+json"
MAX_BODY = 1 << 20  # one journal line is a few hundred bytes


class Rejected(Exception):
    """An event the adapter will never accept: 400, so that resending it changes nothing."""


Handle = Callable[[list[dict]], object]


def parse(content_type: str, body: bytes) -> list[dict]:
    kind = content_type.split(";", 1)[0].strip().lower()
    if kind not in (STRUCTURED, BATCH):
        raise ValueError(f"expected {STRUCTURED} or {BATCH}, got {kind or 'nothing'}")
    value = json.loads(body)
    found = value if kind == BATCH else [value]
    if not isinstance(found, list) or not all(isinstance(e, dict) for e in found):
        raise Rejected("expected a JSON object, or an array of them in batched mode")
    return found


def handler(handle: Handle, token: str | None, failed: type[Exception]):
    lock = threading.Lock()  # one request at a time: two events on one issue never race

    class Receiver(BaseHTTPRequestHandler):
        server_version = "uske"

        def _reply(self, code: int, value: object) -> None:
            text = json.dumps(value).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(text)))
            self.end_headers()
            self.wfile.write(text)

        def do_GET(self) -> None:
            self._reply(200, {"ok": True})

        def do_POST(self) -> None:
            if token:
                given = self.headers.get("Authorization", "")
                if not hmac.compare_digest(given.encode(), f"Bearer {token}".encode()):
                    return self._reply(401, {"error": "a bearer token is required"})
            size = int(self.headers.get("Content-Length") or 0)
            if size > MAX_BODY:
                return self._reply(413, {"error": "body too large"})
            try:
                received = parse(
                    self.headers.get("Content-Type", ""), self.rfile.read(size)
                )
            except ValueError as exc:  # JSONDecodeError included
                code = 400 if isinstance(exc, json.JSONDecodeError) else 415
                return self._reply(code, {"error": str(exc)})
            except Rejected as exc:
                return self._reply(400, {"error": str(exc)})
            with lock:
                try:
                    done = handle(received)
                except Rejected as exc:
                    return self._reply(400, {"error": str(exc)})
                except failed as exc:
                    print(f"error: {exc}", file=sys.stderr)
                    return self._reply(502, {"error": str(exc)})
            self._reply(200, {"applied": len(received), "changes": done})

        def log_message(self, format: str, *args) -> None:
            print(f"{self.address_string()} {format % args}", file=sys.stderr)

    return Receiver


def server(
    address: tuple[str, int], handle: Handle, token: str | None, failed: type[Exception]
):
    return ThreadingHTTPServer(address, handler(handle, token, failed))
