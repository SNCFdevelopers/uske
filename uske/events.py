"""Each journal line is a CloudEvent 1.0, in structured JSON mode (ADR-0033).

uske's code reads and writes flat lines (`ts`, `digest`, `state`, ...). The envelope is the
journal's storage format and the contract with the adapters that carry decisions to other tools:
`wrap` puts a flat line in it, `unwrap` takes it out.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    model_validator,
)

SPECVERSION = "1.0"
PREFIX = "io.github.sncfdevelopers.uske"
DECISION = f"{PREFIX}.decision.recorded"
PLACEMENT = f"{PREFIX}.placement.recorded"
VERDICT = f"{PREFIX}.verdict.signed"
REMOVAL = f"{PREFIX}.placement.removed"
TYPES = (DECISION, PLACEMENT, VERDICT, REMOVAL)
# versioned by its file name: a breaking change to `data` gets a new file, never an edit
DATASCHEMA = (
    "https://raw.githubusercontent.com/SNCFdevelopers/uske/main/"
    "docs/reference/schemas/journal-data-v3.schema.json"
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
# what the envelope carries outside `data`, and what `data` never repeats
LIFTED = ("ts", "digest")
ENV = "USKE_INSTANCE"


class EventError(ValueError):
    """A journal line that is not a CloudEvent uske wrote."""


TIME = r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$"
NonEmpty = Annotated[str, StringConstraints(min_length=1)]


def _no_default(schema: dict) -> None:
    """An absent key is absent: uske never writes null, so the schema shows no default."""
    schema.pop("default", None)


def _optional(description: str):
    return Field(default=None, description=description, json_schema_extra=_no_default)


class JournalData(BaseModel):
    """The `data` of a journal line (ADR-0005: pydantic at the boundary). The published JSON
    Schema is generated from this model: `uv run python -m uske.events`."""

    model_config = ConfigDict(
        strict=True,
        extra="allow",  # a line written by hand may carry keys of its own
        title="uske journal line data, version 3",
        json_schema_extra={
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "$id": DATASCHEMA,
            "description": (
                "The `data` of a uske journal line, a CloudEvent of type "
                f"{', '.join(TYPES)}. The digest is the event's `subject`, the "
                "time of the write its `time`. A line written by hand may carry keys "
                "of its own."
            ),
            "not": {"anyOf": [{"required": [k]} for k in LIFTED]},
        },
    )

    state: NonEmpty = Field(
        description="An outcome uske writes (direct-placement, remediation-required, "
        "rejected, inconclusive), or a state written by hand (placed-by-exception, "
        "abandoned)."
    )
    owners: list[str] = Field(
        description="The policy's owners, Backstage entity refs, as knock stamps them in "
        "io.knock.owners: every import's, each once."
    )
    ref: str = _optional("The image reference that was judged.")
    ruleset: str = _optional("The rule set the verdict was given under.")
    reason: str = _optional("Why, as listed in docs/reference/reasons.md.")
    report: str = _optional("The report, as a path relative to the journal's root.")
    run: str = _optional("The screening that wrote the line: an id or its URL.")
    source: str = _optional(
        "The source digest it was built from: on a held image's line, and on the line of a placed "
        "image analyzed again."
    )
    rebuilt: str = _optional("On a closing line: the held image that was refused.")
    repairable: bool = _optional(
        "On a first-gate refusal: every failed rule is repairable."
    )
    epoch: str = _optional(
        "On a held image's line: the remediation order it was built under."
    )
    placed: str = _optional(
        "On a placement line: the digest the placer wrote at the destination."
    )
    transform_version: str = _optional(
        "On a uske/transformation-refused closing line: the transform version refused.",
    )
    analyzed_at: str = _optional(
        "When the judge analyzed the image. A replayed playbook keeps the date of the "
        "analysis, older than the event's `time`."
    )
    standing: bool = _optional(
        "On a decision: the image was already placed when it was judged. On a removal: the "
        "image is still placed elsewhere."
    )
    destination: str = _optional(
        "On a placement, a signed verdict or a removal: the repository of the placed image."
    )
    signed: str = _optional(
        "On a signed verdict: the placed digest. `report` is what the verdict rests on."
    )
    removed: str = _optional(
        "On a removal: the placed digest the registry no longer holds."
    )
    ts_origin: str = _optional("On a line written by hand: the date its author wrote.")
    arbitration: dict = _optional("On a line written by hand: who decided, and why.")

    @model_validator(mode="before")
    @classmethod
    def _lifted(cls, value):
        if isinstance(value, dict):
            clash = [k for k in LIFTED if k in value]
            if clash:
                raise ValueError(f"data must not carry {', '.join(clash)}")
        return value


class Event(BaseModel):
    """A journal line: a CloudEvent 1.0 of one of uske's types."""

    model_config = ConfigDict(
        strict=True, extra="allow"
    )  # extension attributes are allowed

    specversion: Literal["1.0"]
    id: NonEmpty
    source: NonEmpty
    type: Literal[DECISION, PLACEMENT, VERDICT, REMOVAL]  # type: ignore[valid-type]
    subject: NonEmpty
    time: Annotated[str, StringConstraints(pattern=TIME)]
    datacontenttype: Literal["application/json"] = CONTENT_TYPE
    dataschema: str | None = None
    data: JournalData


def _check(event: object) -> None:
    try:
        Event.model_validate(event)
    except ValidationError as exc:
        first = exc.errors()[0]
        where = ".".join(str(p) for p in first["loc"])
        if first["type"] == "model_type" and not first["loc"]:
            raise EventError("not a JSON object") from None
        missing = [
            str(e["loc"][0])
            for e in exc.errors()
            if e["type"] == "missing" and len(e["loc"]) == 1
        ]
        if missing:
            raise EventError(
                f"not a CloudEvent: missing {', '.join(missing)}"
            ) from None
        raise EventError(
            f"{where}: {first['msg']}" if where else first["msg"]
        ) from None


def schema() -> dict:
    """The JSON Schema of `data`, as published under docs/reference/schemas/."""
    return JournalData.model_json_schema()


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


def _type(line: dict) -> str:
    """A record states a fact the placer made or met; every other line is a decision."""
    for key, kind in (("placed", PLACEMENT), ("signed", VERDICT), ("removed", REMOVAL)):
        if line.get(key):
            return kind
    return DECISION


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
            "type": _type(line),
            "subject": line["digest"],
            "time": line["ts"],
            "datacontenttype": CONTENT_TYPE,
            "dataschema": DATASCHEMA,
            "data": data,
        }
        event["id"] = event_id(event)
        event = {k: event[k] for k in ATTRIBUTES}
        _check(event)  # never write a line uske would refuse to read
        return event


def unwrap(event: object) -> dict:
    """The flat line an event carries: `time` as `ts`, `subject` as `digest`, then `data`.

    `owners` routes the event and stays in the envelope: the flat line is the decision."""
    _check(event)
    data = event["data"]  # the line as written, in its own key order
    flat = {k: v for k, v in data.items() if k != "owners"}
    return {"ts": event["time"], "digest": event["subject"], **flat}


if __name__ == "__main__":  # pragma: no cover
    print(json.dumps(schema(), indent=2, ensure_ascii=False))
