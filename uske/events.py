"""Each journal line is a CloudEvent 1.0, in structured JSON mode (ADR-0033).

uske's code reads and writes flat lines (`ts`, `digest`, `state`, ...). The envelope is the
journal's storage format and the contract with the adapters that carry decisions to other tools:
`wrap` puts a flat line in it, `unwrap` takes it out.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from urllib.parse import urlsplit

SPECVERSION = "1.0"
PREFIX = "io.github.sncfdevelopers.uske"
DECISION = f"{PREFIX}.decision.recorded"
PLACEMENT = f"{PREFIX}.placement.recorded"
TYPES = (DECISION, PLACEMENT)
# versioned by its file name: a breaking change to `data` gets a new file, never an edit
DATASCHEMA = (
    "https://raw.githubusercontent.com/SNCFdevelopers/uske/main/"
    "docs/reference/schemas/journal-data-v1.schema.json"
)
CONTENT_TYPE = "application/json"
# the attributes uske writes, in this order; `id` is the hash of all the others
ATTRIBUTES = (
    "specversion",
    "id",
    "source",
    "type",
    "subject",
    "time",
    "datacontenttype",
    "dataschema",
    "data",
)
REQUIRED = ("specversion", "id", "source", "type", "subject", "time", "data")
# what the envelope carries outside `data`, and what `data` never repeats
LIFTED = ("ts", "digest")
ENV = "USKE_INSTANCE"


class EventError(ValueError):
    """A journal line that is not a CloudEvent uske wrote."""


def check_instance(uri: str | None) -> str:
    """The URI naming this uske installation: absolute, without query, fragment or final `/`."""
    if not uri:
        raise EventError(
            f"set --instance or {ENV}: the URI that names this uske installation"
            " (the CloudEvents source of its journal lines)"
        )
    parts = urlsplit(uri)
    if not parts.scheme or not (parts.netloc or parts.path):
        raise EventError(f"--instance must be an absolute URI, got {uri!r}")
    if parts.query or parts.fragment or uri.endswith("/"):
        raise EventError(
            f"--instance takes no query, fragment or final '/', got {uri!r}"
        )
    return uri


def event_id(event: dict) -> str:
    """The SHA-256 of the event's canonical JSON, `id` aside: a resent line keeps its id."""
    body = {k: v for k, v in event.items() if k != "id"}
    text = json.dumps(body, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(text.encode()).hexdigest()


@dataclass(frozen=True)
class Envelope:
    """What wraps one policy's lines: the instance, the policy and the policy's owners."""

    instance: str
    policy: str
    owners: tuple[str, ...] = ()

    @property
    def source(self) -> str:
        return f"{self.instance}/policies/{self.policy}"

    def wrap(self, line: dict) -> dict:
        data = {k: v for k, v in line.items() if k not in LIFTED}
        data["owners"] = list(self.owners)
        event = {
            "specversion": SPECVERSION,
            "source": self.source,
            # a placement line records a fact the placer made, not a verdict
            "type": PLACEMENT if line.get("placed") else DECISION,
            "subject": line["digest"],
            "time": line["ts"],
            "datacontenttype": CONTENT_TYPE,
            "dataschema": DATASCHEMA,
            "data": data,
        }
        event["id"] = event_id(event)
        return {k: event[k] for k in ATTRIBUTES}


def unwrap(event: object) -> dict:
    """The flat line an event carries: `time` as `ts`, `subject` as `digest`, then `data`.

    `owners` routes the event and stays in the envelope: the flat line is the decision."""
    if not isinstance(event, dict):
        raise EventError("not a JSON object")
    missing = [k for k in REQUIRED if k not in event]
    if missing:
        raise EventError(f"not a CloudEvent: missing {', '.join(missing)}")
    if event["specversion"] != SPECVERSION:
        raise EventError(f"specversion {event['specversion']!r} is not {SPECVERSION}")
    if event["type"] not in TYPES:
        raise EventError(f"unknown type {event['type']!r}")
    for key in ("id", "source", "subject", "time"):
        if not isinstance(event[key], str) or not event[key]:
            raise EventError(f"{key} must be a non-empty string")
    data = event["data"]
    if not isinstance(data, dict):
        raise EventError("data must be a JSON object")
    clash = [k for k in LIFTED if k in data]
    if clash:
        raise EventError(f"data must not carry {', '.join(clash)}")
    flat = {k: v for k, v in data.items() if k != "owners"}
    return {"ts": event["time"], "digest": event["subject"], **flat}
