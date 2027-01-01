"""The images already placed, judged again: which ones, on which report, and the verdicts due.

knock plans nothing for an image already placed, so a screening never meets it again. This module
finds it in the journal instead. When the track's playbook changes, the current one is replayed
on the report uske kept (`regis evaluate`, no new analysis), and knock signs the new verdict on
the placed digest (`knock sign-verdicts`).

Pure: it reads flat journal lines and returns what is owed. The caller reads and writes.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict

from uske.outcomes import Outcome
from uske.results import (
    REOPENED,
    ResultLine,
    by_hand,
    is_record,
    last_verdicts,
    outdated,
)

PASSED, FAILED = "PASSED", "FAILED"


@dataclass(frozen=True)
class Placed:
    """One image in the registry, as the journal knows it."""

    digest: str  # what knock wrote at the destination
    destination: str | None  # None on a line written before uske kept it
    source: str  # the digest of the placement line
    judged: str  # the digest whose judgment holds for it: its own, or the source's it inherits
    signed: str | None  # the report of the last verdict signed on it


@dataclass(frozen=True)
class Verdict:
    """A verdict knock has yet to sign on a placed image."""

    image: Placed
    decision: dict  # the journal line it rests on

    @property
    def result(self) -> str:
        accepted = self.decision["state"] == Outcome.DIRECT_PLACEMENT
        return PASSED if accepted else FAILED

    @property
    def key(self) -> tuple[str | None, str]:
        return self.image.destination, self.image.digest


def placed(lines: list[dict]) -> list[Placed]:
    """Every image the journal records as placed, and not as gone since."""
    decided = last_verdicts(lines)
    found: dict[tuple[str | None, str], Placed] = {}
    for line in lines:
        if digest := line.get("placed"):
            found[(line.get("destination"), digest)] = Placed(
                digest=digest,
                destination=line.get("destination"),
                source=line["digest"],
                # an image held in the transit was judged by its own digest; a copy or an
                # additive rebuild inherits its source's verdict
                judged=digest if digest in decided else line["digest"],
                signed=line.get("report"),
            )
        elif digest := line.get("signed"):
            key = (line.get("destination"), digest)
            if key in found:
                found[key] = Placed(
                    **{**vars(found[key]), "signed": line.get("report")}
                )
        elif digest := line.get("removed"):
            found.pop((line.get("destination"), digest), None)
    return list(found.values())


def _left_alone(image: Placed, decided: dict[str, dict]) -> bool:
    """Whether a person decided on this image, or on the source it was built from."""
    own, source = decided.get(image.judged), decided.get(image.source)
    if own is not None and by_hand(own):
        return True
    # a reopened source asks for a judgment of the source, not of what was built from it
    return source is not None and by_hand(source) and source.get("reason") != REOPENED


def to_replay(lines: list[dict], ruleset: str) -> list[Placed]:
    """The placed images last decided under another playbook than `ruleset`, once per judged
    digest."""
    decided = last_verdicts(lines)
    owed: dict[str, Placed] = {}
    for image in placed(lines):
        if outdated(decided.get(image.judged), ruleset) and not _left_alone(
            image, decided
        ):
            owed.setdefault(image.judged, image)
    return list(owed.values())


def _judgments(lines: list[dict], digest: str) -> list[dict]:
    """The judgments of `digest` itself that kept a report: not a closing line, which cites the
    held image's."""
    return [
        line
        for line in lines
        if line["digest"] == digest
        and line.get("report")
        and not is_record(line)
        and not line.get("rebuilt")
    ]


def last_report(lines: list[dict], digest: str) -> str | None:
    """The report of the last judgment of `digest` that kept one. A later line without a report
    (a tool that failed, a missing transit) changes nothing in what was found in the image."""
    found = _judgments(lines, digest)
    return found[-1]["report"] if found else None


def due(lines: list[dict]) -> list[Verdict]:
    """The verdicts to sign: the last conclusive judgment of a placed image rests on another
    report than the last verdict signed on it. Read from the journal alone, so a signature that
    failed is still due at the next screening."""
    decided = last_verdicts(lines)
    out = []
    for image in placed(lines):
        if image.destination is None or _left_alone(image, decided):
            continue
        conclusive = [
            line
            for line in _judgments(lines, image.judged)
            if line["state"] != Outcome.INCONCLUSIVE and not by_hand(line)
        ]
        if conclusive and conclusive[-1]["report"] != image.signed:
            out.append(Verdict(image, conclusive[-1]))
    return out


# --- knock's documents ------------------------------------------------------------------------


class _Knock(BaseModel):
    model_config = ConfigDict(strict=True, extra="allow")


class SignedVerdict(_Knock):
    destination: str
    digest: str
    status: Literal["signed", "unchanged", "absent", "refused", "failed"]
    message: str | None = None


class SignedVerdicts(_Knock):
    apiVersion: Literal["knock.io/v1alpha1"] = "knock.io/v1alpha1"
    kind: Literal["SignedVerdicts"] = "SignedVerdicts"
    entries: list[SignedVerdict] = []


def rejudgments(verdicts: list[tuple[Verdict, str]]) -> dict:
    """What `knock sign-verdicts` reads: each verdict, and the path of its report."""
    return {
        "apiVersion": "knock.io/v1alpha1",
        "kind": "Rejudgments",
        "entries": [
            {
                "destination": v.image.destination,
                "digest": v.image.digest,
                "result": v.result,
                "evidence": {"report": report},
            }
            for v, report in verdicts
        ],
    }


def from_signed(
    signed: dict, lines: list[dict], *, ts: str, run: str | None
) -> tuple[list[dict], list[str]]:
    """(the journal lines of knock's SignedVerdicts, what knock could not sign).

    A signed verdict names the report it rests on; an image the registry no longer holds is
    recorded as gone, and never asked for again. What was refused or failed gets no line: the
    verdict stays due."""
    owed = {v.key: v for v in due(lines)}
    standing = placed(lines)
    out, problems = [], []
    for entry in signed.get("entries") or []:
        key = (entry["destination"], entry["digest"])
        if entry["status"] in ("refused", "failed"):
            why = entry.get("message") or "no reason given"
            problems.append(f"{key[0]}@{key[1]}: {entry['status']}: {why}")
            continue
        verdict = owed.get(key)
        if verdict is None:
            continue  # recorded already: a step run twice
        base = {
            "ts": ts,
            "ref": verdict.decision.get("ref") or "",
            "digest": verdict.image.judged,
            "state": verdict.decision["state"],
            "ruleset": verdict.decision["ruleset"],
            "destination": key[0],
            "run": run,
        }
        if entry["status"] == "absent":
            standing = [p for p in standing if (p.destination, p.digest) != key]
            left = any(p.judged == verdict.image.judged for p in standing)
            line = ResultLine(**base, removed=key[1], standing=left or None)
        else:
            line = ResultLine(**base, signed=key[1], report=verdict.decision["report"])
        out.append(line.to_dict())
    return out, problems
