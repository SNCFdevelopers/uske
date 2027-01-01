"""The images already placed, judged again: which ones, on which report, and the verdicts due.

knock plans nothing for an image already placed, so a screening never meets it again. This module
finds it in the journal instead. When the track's playbook changes, the current one is replayed
on the report uske kept (`regis evaluate`, no new analysis), and knock signs the new verdict on
the placed digest (`knock sign-verdicts`).

A verdict also ages, and its readers refuse one older than they tolerate. `to_renew` lists the
placed images to analyze again: a new analysis is a judgment of the placed digest itself.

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
    # an analysis of the placed digest that did not conclude leaves it its source's verdict
    own = {
        line["digest"]
        for line in lines
        if not is_record(line)
        and (line["state"] != Outcome.INCONCLUSIVE or by_hand(line))
    }
    found: dict[tuple[str | None, str], Placed] = {}
    for line in lines:
        if digest := line.get("placed"):
            found[(line.get("destination"), digest)] = Placed(
                digest=digest,
                destination=line.get("destination"),
                source=line["digest"],
                # an image held in the transit was judged by its own digest, and so is a renewed
                # one; a copy or an additive rebuild inherits its source's verdict until then
                judged=digest if digest in own else line["digest"],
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


def _conclusive(lines: list[dict], digest: str) -> dict | None:
    """The last judgment of `digest` that decided something, and kept its report."""
    found = [
        line
        for line in _judgments(lines, digest)
        if line["state"] != Outcome.INCONCLUSIVE and not by_hand(line)
    ]
    return found[-1] if found else None


@dataclass(frozen=True)
class Renewal:
    """A placed image to analyze again."""

    image: Placed
    ref: str
    analyzed_at: (
        str  # the findings its verdict rests on; empty when the journal does not say
    )
    attempted_at: (
        str  # the last analysis, concluded or not: who waited longest goes first
    )


def in_doubt(line: dict | None) -> bool:
    """Whether the last thing said of a placed image is that nobody could judge it again."""
    return (
        line is not None
        and bool(line.get("standing"))
        and line["state"] == Outcome.INCONCLUSIVE
    )


def to_renew(lines: list[dict], before: str) -> list[Renewal]:
    """The placed images whose findings date from before `before`, once per placed digest; and,
    whatever their age, those a replay could not conclude on: only a new analysis can."""
    decided = last_verdicts(lines)
    owed: dict[str, Renewal] = {}
    for image in placed(lines):
        if image.destination is None or _left_alone(image, decided):
            continue
        judgment = _conclusive(lines, image.judged) or {}
        analyzed_at = judgment.get("analyzed_at") or ""
        own, held = decided.get(image.digest), decided.get(image.judged)
        if not (analyzed_at < before or in_doubt(own) or in_doubt(held)):
            continue
        tried = own["ts"] if own is not None and in_doubt(own) else ""
        owed.setdefault(
            image.digest,
            Renewal(
                image,
                ref=(held or {}).get("ref") or image.destination,
                analyzed_at=analyzed_at,
                attempted_at=max(analyzed_at, tried),
            ),
        )
    return list(owed.values())


def unanalyzed(lines: list[dict], run: str) -> list[Verdict]:
    """The verdicts in force on the images `run` could not conclude on. Asking knock to sign one
    again changes nothing on an image that is there, and tells when it is gone: regis does not, it
    writes a report on an image it cannot pull, every rule left incomplete."""
    decided = last_verdicts(lines)
    out = []
    for image in placed(lines):
        own = decided.get(image.digest)
        judgment = _conclusive(lines, image.judged)
        if (
            judgment is not None
            and image.destination is not None
            and own is not None
            and in_doubt(own)
            and own.get("run") == run
            and judgment["report"] == image.signed  # otherwise it is due
        ):
            out.append(Verdict(image, judgment))
    return out


def due(lines: list[dict]) -> list[Verdict]:
    """The verdicts to sign: the last conclusive judgment of a placed image rests on another
    report than the last verdict signed on it. Read from the journal alone, so a signature that
    failed is still due at the next screening."""
    decided = last_verdicts(lines)
    out = []
    for image in placed(lines):
        if image.destination is None or _left_alone(image, decided):
            continue
        judgment = _conclusive(lines, image.judged)
        if judgment is not None and judgment["report"] != image.signed:
            out.append(Verdict(image, judgment))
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


def _in_force(
    lines: list[dict], standing: list[Placed], key: tuple[str, str]
) -> Verdict | None:
    for image in standing:
        if (image.destination, image.digest) == key:
            judgment = _conclusive(lines, image.judged)
            return Verdict(image, judgment) if judgment is not None else None
    return None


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
        if verdict is None and entry["status"] == "absent":
            verdict = _in_force(lines, standing, key)  # asked by `unanalyzed`
        if verdict is None:
            continue  # recorded already: a step run twice, or a verdict that was in force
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
