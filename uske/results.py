"""One append-only results file per policy; its refusal lines are journal lines (D-22).

On disk each line is a CloudEvent (ADR-0033); here, as everywhere in uske, lines are flat.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path

from uske import events
from uske.outcomes import Outcome

REOPENED = "uske/reopened"  # written by hand: the source is judged again (SDR-0016)


@dataclass(frozen=True)
class ResultLine:
    ts: str
    ref: str
    digest: str
    state: str
    ruleset: str
    reason: str | None = None
    report: str | None = None
    run: str | None = None  # the screening that wrote the line: an id or its URL
    source: str | None = (
        None  # on a held image's line: the source digest it was built from
    )
    rebuilt: str | None = None  # on a closing line: the held image that was refused
    # on a first-gate refusal: the playbook's failed rules are all repairable under the track
    repairable: bool | None = None
    epoch: str | None = (
        None  # on a held image's line: the remediation order it was built under
    )
    placed: str | None = (
        None  # on a placement line: the digest knock wrote at the destination
    )
    # on a `uske/transformation-refused` closing line: the transform version refused
    transform_version: str | None = None
    analyzed_at: str | None = None  # when regis analyzed the image: the findings' age
    # the image was already placed when it was judged (`uske.standing`)
    standing: bool | None = None
    # on a placement, `signed` or `removed` line: the repository the image is placed in
    destination: str | None = None
    signed: str | None = None  # the placed digest knock signed a new verdict on
    removed: str | None = None  # the placed digest the registry no longer holds

    def to_dict(self) -> dict:
        return {k: v for k, v in asdict(self).items() if v is not None}


def path_for(results_dir: str | Path, policy_name: str) -> Path:
    return Path(results_dir) / f"{policy_name}.jsonl"


def read(path: Path) -> list[dict]:
    if not path.exists():
        return []
    # Split on "\n" only: splitlines() also breaks on U+2028, U+2029, \x0b, \x0c and
    # \x1c, which JSON allows raw inside a string (a hand-written arbitration line).
    lines = (line.removesuffix("\r") for line in path.read_text("utf-8").split("\n"))
    return [events.unwrap(json.loads(line)) for line in lines if line.strip()]


def is_record(line: dict) -> bool:
    """Whether the line records what was done to a placed image, and decides nothing."""
    return bool(line.get("placed")) or _after_placement(line)


def _after_placement(line: dict) -> bool:
    return bool(line.get("signed") or line.get("removed"))


def last_states(lines: list[dict]) -> dict[str, str]:
    """digest -> its last recorded state."""
    # a verdict signed late repeats an older decision's state: it must not hide the last one
    return {
        line["digest"]: line["state"] for line in lines if not _after_placement(line)
    }


def last_verdicts(lines: list[dict]) -> dict[str, dict]:
    """digest -> its last line that is a decision, not a record."""
    return {line["digest"]: line for line in lines if not is_record(line)}


def by_hand(line: dict) -> bool:
    """Whether a person wrote this line: a playbook change leaves it alone.

    An arbitration, an imported line, a reopening, or a state `uske` never writes. So is a decided
    state that names no playbook: `uske` decides under one, a person writes `"ruleset": "none"`."""
    return (
        bool(line.get("arbitration") or line.get("ts_origin"))
        or line.get("reason") == REOPENED
        or line["state"] not in set(Outcome)
        or (
            line["state"] != Outcome.INCONCLUSIVE
            and not (line.get("ruleset") or "").startswith("sha256:")
        )
    )


def outdated(verdict: dict | None, ruleset: str) -> bool:
    """Whether `uske` took this decision (a line of `last_verdicts`, never a placement) under
    another playbook than `ruleset`."""
    return (
        verdict is not None
        and not by_hand(verdict)
        and verdict.get("ruleset") != ruleset
    )


def pending(candidates: list[dict], lines: list[dict], ruleset: str) -> list[dict]:
    """Candidates never decided, those whose last outcome was inconclusive (retried), and those
    `uske` decided under another playbook than `ruleset`, the one the track names now.

    A closing line carries the playbook that refused the held image: it is reopened the same
    way, and its source judged from the start."""
    states, verdicts = last_states(lines), last_verdicts(lines)

    return [
        c
        for c in candidates
        if states.get(c["digest"], Outcome.INCONCLUSIVE) == Outcome.INCONCLUSIVE
        or outdated(verdicts.get(c["digest"]), ruleset)
    ]


def attempts(lines: list[dict], source: str) -> int:
    """Held images left without a verdict for `source` since the last line written on `source` itself."""
    count = 0
    for line in lines:
        if line["digest"] == source and not _after_placement(line):
            count = 0
        elif (
            line.get("source") == source
            and line["state"] == Outcome.INCONCLUSIVE
            and not line.get("standing")  # a renewal: the image is placed, not held
        ):
            count += 1
    return count


class _Placements:
    """What the journal already records about the images placed: a record is written once."""

    def __init__(self) -> None:
        self.sources: set[tuple] = set()  # (source, destination, placed digest)
        self.signed: dict[tuple, str | None] = {}  # (destination, digest) -> its report

    def adds(self, line: dict) -> bool:
        where = line.get("destination")
        if digest := line.get("placed"):
            return (line["digest"], where, digest) not in self.sources
        if digest := line.get("signed"):
            return self.signed.get((where, digest)) != line.get("report")
        return (where, line.get("removed")) in self.signed

    def note(self, line: dict) -> None:
        where = line.get("destination")
        if digest := line.get("placed"):
            self.sources.add((line["digest"], where, digest))
            self.signed[(where, digest)] = line.get("report")
        elif digest := line.get("signed"):
            self.signed[(where, digest)] = line.get("report")
        elif digest := line.get("removed"):  # placed again, it is recorded again
            self.signed.pop((where, digest), None)
            self.sources = {s for s in self.sources if s[1:] != (where, digest)}


def _renews(line: dict, last: dict) -> bool:
    """Whether this is another analysis than `last`; a step run twice has the same run and report."""
    return bool(line.get("standing")) and any(
        line.get(k) != last.get(k) for k in ("report", "run")
    )


def keep(existing: list[dict], new_lines: list[dict]) -> tuple[list[dict], list[str]]:
    """The new lines to write, and `stale`. A line that repeats a digest's last state is
    dropped (D-27), unless it records something new about a placed image, or the same state
    under another playbook: without that line, `pending` would have the digest judged
    again at every screening. The refusal of another transform version is kept too: without it,
    the placer would build that version again at every screening. So is a new analysis of an image
    already placed: it renews the verdict's age, or says when it was last tried. A line older than that digest's newest line is dropped too: the
    journal only moves forward, so replaying a step never reopens a decision. `stale` describes
    the lines dropped for age."""
    newest: dict[str, str] = {}  # digest -> the ts of its newest line
    placements = _Placements()
    states, verdicts = last_states(existing), last_verdicts(existing)
    for line in existing:
        digest = line["digest"]
        newest[digest] = max(line.get("ts") or "", newest.get(digest, ""))
        placements.note(line)
    kept, stale = [], []
    for line in new_lines:
        digest = line["digest"]
        # ponytail: second resolution — a replay inside the same second as the newer line is not caught; the workflow never does that
        if line["ts"] < newest.get(digest, ""):
            stale.append(f"stale: {digest} {line['ts']} is older than {newest[digest]}")
            continue
        if is_record(line):
            new = placements.adds(line)
        else:
            version = line.get("transform_version")
            closed = verdicts.get(digest, {}).get("transform_version")
            new = (
                line["state"] != states.get(digest)
                or outdated(verdicts.get(digest), line.get("ruleset", ""))
                or (bool(version and closed) and version != closed)
                or _renews(line, verdicts.get(digest, {}))
            )
        if not new:
            continue
        kept.append(line)
        newest[digest] = line["ts"]
        placements.note(line)
        states |= last_states([line])
        verdicts |= last_verdicts([line])
    return kept, stale


def overridden(
    existing: list[dict], new_lines: list[dict], run: str, since: str
) -> tuple[list[dict], list[str]]:
    """New lines minus those on a digest that another run, or a hand, wrote on after `since` (spec journal-storage)."""
    # ponytail: several winners on one digest, the message names the last in file order, not the
    # newest by ts; the refusal is right either way. Keep the max ts if a message ever misleads.
    winners = {
        line["digest"]: line
        for line in existing
        if (line.get("ts") or "") > since and line.get("run") != run
    }
    # a record states a fact (knock already placed the image, or signed): it is never refused
    lost = [
        line for line in new_lines if line["digest"] in winners and not is_record(line)
    ]
    kept = [line for line in new_lines if not any(line is x for x in lost)]
    refused = [
        f"{line['digest']}: {w['state']}{' (' + w['reason'] + ')' if w.get('reason') else ''} of {w['ts']} "
        f"wins over this run's {line['state']}"
        for line in lost
        if (w := winners[line["digest"]])
    ]
    return kept, refused


def encode(lines: list[dict], envelope: events.Envelope | None) -> str:
    """The lines as the journal holds them: one CloudEvent per line."""
    wrapped = [envelope.wrap(line) for line in lines] if envelope else lines
    return "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in wrapped)


def append(
    path: Path,
    new_lines: list[dict],
    rule=keep,
    *,
    envelope: events.Envelope | None,
) -> tuple[int, list[str]]:
    """Append in a single write; returns (written, stale), see `keep` (the default `rule`).

    `envelope` wraps each kept line; without one, the lines are already events (a migration)."""
    kept, stale = rule(read(path), new_lines)
    if kept:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a") as out:
            out.write(encode(kept, envelope))
    return len(kept), stale
