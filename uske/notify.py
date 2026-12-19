"""The `notify` step: send a policy's journal lines, as they are, to the sinks a deployment names.

Each journal line is already a CloudEvent (ADR-0033). `notify` posts the lines a sink has not
accepted yet, one by one, over the CloudEvents HTTP binding in structured mode, and moves that
sink's cursor past the last one it accepted. uske knows nothing of the targets: an adapter behind
each URL receives every event and filters on its side. A failed delivery never fails the
screening: the decisions are already in the journal, and the next screening sends them again.
"""

from __future__ import annotations

import hashlib
import json
import re
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from urllib.parse import urlsplit

ENV_SINKS = "USKE_NOTIFY_SINKS"
ENV_TOKEN = "USKE_NOTIFY_TOKEN"
# the structured content mode of the CloudEvents HTTP binding
CONTENT_TYPE = "application/cloudevents+json; charset=UTF-8"
TIMEOUT = 10  # seconds per request: a slow sink never holds a screening for long


class SinkError(Exception):
    """A sink that refused an event or could not be reached."""


class ConfigError(ValueError):
    """A sink list that cannot be used."""


Post = Callable[[str, bytes, dict[str, str]], None]


def sinks(values: list[str] | None, env: str | None) -> list[str]:
    """`--sink` values, else USKE_NOTIFY_SINKS (separated by spaces, commas or new lines)."""
    found = list(values or []) or [s for s in re.split(r"[\s,]+", env or "") if s]
    for url in found:
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https") or not parts.netloc:
            raise ConfigError(f"a sink is an http(s) URL, got {url!r}")
        if parts.username or parts.password:
            raise ConfigError(
                f"{parts.netloc}: no credentials in a sink URL, use {ENV_TOKEN}"
            )
    return list(dict.fromkeys(found))  # each sink once


def sink_key(url: str) -> str:
    """The name of a sink's cursor: never the URL itself, which may carry a path or a query."""
    return hashlib.sha256(url.encode()).hexdigest()[:16]


def http_post(token: str | None = None, timeout: int = TIMEOUT) -> Post:
    def post(url: str, body: bytes, headers: dict[str, str]) -> None:
        if token:
            headers = {**headers, "Authorization": f"Bearer {token}"}
        request = urllib.request.Request(url, data=body, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                response.read()
        except urllib.error.HTTPError as exc:
            raise SinkError(f"HTTP {exc.code}") from None
        except (urllib.error.URLError, OSError) as exc:
            reason = getattr(exc, "reason", exc)
            raise SinkError(str(reason)) from None

    return post


@dataclass
class Delivery:
    """What one sink got from one policy's journal."""

    sink: str
    sent: int = 0
    pending: int = 0
    error: str | None = None
    notes: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        out = {"sink": self.sink, "sent": self.sent}
        if self.error:
            out |= {"error": self.error, "pending": self.pending}
        return out


def _after(events: list[dict], cursor: str | None) -> tuple[list[dict], str | None]:
    """The events after the cursor's, and a note when the cursor names no event in the journal."""
    if cursor is None:
        return events, None
    for i in range(len(events) - 1, -1, -1):
        if events[i].get("id") == cursor:
            return events[i + 1 :], None
    # ids are deterministic (ADR-0033): sending the whole journal again is harmless
    return events, f"cursor {cursor[:12]}… is not in the journal: sending every line"


def deliver(store, policy: str, urls: list[str], post: Post) -> list[Delivery]:
    """Send `policy`'s lines each sink has not accepted yet; never raises for a sink."""
    raw = store.raw(policy)  # the lines exactly as the journal holds them
    events = [json.loads(text) for _, _, text in raw]
    out = []
    for url in urls:
        key, result = sink_key(url), Delivery(url)
        todo, note = _after(events, store.get_cursor(policy, key))
        if note:
            result.notes.append(note)
        last = None
        for n, event in enumerate(todo):
            body = json.dumps(event, ensure_ascii=False, separators=(",", ":")).encode()
            try:
                post(url, body, {"Content-Type": CONTENT_TYPE})
            except SinkError as exc:
                result.error, result.pending = str(exc), len(todo) - n
                break
            last, result.sent = event["id"], result.sent + 1
        if last is not None:
            store.put_cursor(policy, key, last)
        out.append(result)
    return out
