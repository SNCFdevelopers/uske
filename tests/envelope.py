"""Journal lines as the journal holds them: CloudEvents (ADR-0033)."""

from __future__ import annotations

import json

from uske import events

INSTANCE = "https://uske.example"


def envelope(policy: str = "p") -> events.Envelope:
    return events.Envelope(INSTANCE, policy)


def wrap(line: dict, policy: str = "p") -> dict:
    return envelope(policy).wrap(line)


def dumps(line: dict, policy: str = "p") -> str:
    return json.dumps(wrap(line, policy), ensure_ascii=False)


def journal_text(text: str, policy: str = "p") -> str:
    """`text`, each flat line with `ts` and `digest` wrapped; any other line left as it is."""

    def one(raw: str) -> str:
        body, cr = (raw[:-1], "\r") if raw.endswith("\r") else (raw, "")
        try:
            line = json.loads(body)
        except json.JSONDecodeError:
            return raw
        if not isinstance(line, dict) or not {"ts", "digest"} <= line.keys():
            return raw
        return dumps(line, policy) + cr

    return "\n".join(one(raw) for raw in text.split("\n"))
