"""Read the decision journal for a person (story 2): which decisions, on which image, and why.

Read-only. Lines keep the file's order: the journal only grows, so the file is what happened,
in the order it was written down (SDR-0016).
"""

from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path
from typing import Annotated

from pydantic import AfterValidator, Field, ValidationError, model_validator

from uske import events, journal
from uske.gate import first_error
from uske.outcomes import EXCEPTION, RENAMED_TIERS, Outcome, missing_arbitration

TS = "%Y-%m-%dT%H:%M:%SZ"
# the keys uske writes (results.ResultLine); any other key is rendered as found
WRITTEN = (
    "ts",
    "ref",
    "digest",
    "state",
    "reason",
    "ruleset",
    "report",
    "run",
    "source",
    "rebuilt",
)
ADDED = ("policy", "backdated")  # what this module adds to a line
STATES = {o.value for o in Outcome}
# one pass, so an entity's own `#` and `;` are never escaped again
MERMAID = str.maketrans(
    {"#": "#35;", "%": "#37;", ":": "#58;", ";": "#59;", "\r": " ", "\n": " "}
)


def _exact_ts(value: str) -> str:
    # the round trip rejects what strptime forgives, such as "2026-1-1T0:0:0Z"
    if datetime.strptime(value, TS).strftime(TS) != value:
        raise ValueError(f"ts must be {TS}, got {value!r}")
    return value


class FlatLine(events.JournalData):
    """A journal line as uske's code reads it: what a CloudEvent carries, `time` as `ts` and
    `subject` as `digest`, or a line written by hand (ADR-0005: pydantic at the boundary).
    The fields and their types are `events.JournalData`'s, the published `data` schema."""

    ts: Annotated[str, AfterValidator(_exact_ts)]
    digest: events.NonEmpty
    owners: list[str] = Field(default_factory=list)  # the envelope's, not the line's

    @model_validator(mode="before")
    @classmethod
    def _lifted(cls, value):  # replaces JournalData's: here ts and digest belong
        if isinstance(value, dict) and "policy" in value:
            raise ValueError("the key 'policy' is reserved")
        return value


class JournalError(Exception):
    """A journal that cannot be read in full: nothing is rendered."""


def _no_constant(name: str):
    raise ValueError(f"{name} is not valid JSON")


def _parse(name: str, number: int, text: str, event: bool = False) -> dict:
    """One line, strictly; `name:number` is where an error points. `event`: a journal line,
    a CloudEvent read as its flat line; otherwise a line written by hand, flat."""
    where = f"{name}:{number}"
    try:
        line = json.loads(text, parse_constant=_no_constant)
    except json.JSONDecodeError as exc:
        raise JournalError(f"{where}: {exc.msg}") from exc
    except ValueError as exc:
        raise JournalError(f"{where}: {exc}") from exc
    if not isinstance(line, dict):
        raise JournalError(f"{where}: not a JSON object")
    if event:
        try:
            line = events.unwrap(line)
        except events.EventError as exc:
            raise JournalError(f"{where}: {exc}") from exc
    try:
        FlatLine.model_validate(line)
    except ValidationError as exc:
        raise JournalError(f"{where}: {first_error(exc)}") from exc
    # by hand only: the journal keeps its old lines, a policy repository's file can be fixed
    if not event and line["state"] in RENAMED_TIERS:
        raise JournalError(
            f"{where}: state {line['state']!r} is now named {RENAMED_TIERS[line['state']]!r}"
        )
    if not event and line["state"] == EXCEPTION:
        missing = missing_arbitration(line)
        if missing:
            raise JournalError(f"{where}: {EXCEPTION} needs {' and '.join(missing)}")
    return line


def read_journal(path: Path) -> list[dict]:
    """Parse one journal strictly; any unreadable file or line raises JournalError."""
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise JournalError(f"{path}: {exc}") from exc
    # split on "\n" only: splitlines() would also cut on U+2028 and friends
    return [
        _parse(str(path), n, raw.removesuffix("\r"))
        for n, raw in enumerate(text.split("\n"), 1)
        if raw.strip()
    ]


def load(
    results_dir: Path | str, policy: str | None = None
) -> tuple[list[dict], list[str]]:
    """Every line of the journals, tagged with its policy, in file order; and what was read."""
    store = journal.open_store(results_dir)
    root = str(results_dir).rstrip("/")
    s3 = root.startswith("s3://")
    names = store.names()
    if not names:
        raise JournalError(
            f"{root}: no journal here;"
            " --results is the directory or S3 prefix where the journals live"
        )
    if policy is not None and policy not in names:
        raise JournalError(
            f"no journal for policy {policy!r}; present: {', '.join(names)}"
        )
    lines, read = [], []
    for name in [policy] if policy else names:
        where = f"{root}/{name}" if s3 else f"{root}/{name}.jsonl"
        try:
            raw = store.raw(name)
        except (OSError, UnicodeDecodeError) as exc:
            raise JournalError(f"{where}: {exc}") from exc
        found = [
            _parse(f"{where}/{n}" if s3 else where, i, t, event=True) for n, i, t in raw
        ]
        read.append(f"{where}: {len(found)} lines")
        lines.extend({"policy": name, **line} for line in found)
    return annotate(lines), read


def annotate(lines: list[dict]) -> list[dict]:
    """Mark a line dated before an earlier line of its (policy, digest): written later, backdated."""
    newest: dict[tuple[str, str], str] = {}
    out = []
    for line in lines:
        key = (line["policy"], line["digest"])
        if line["ts"] < newest.get(key, ""):
            line = {**line, "backdated": True}
        newest[key] = max(line["ts"], newest.get(key, ""))
        out.append(line)
    return out


def digest_of(image: str) -> str | None:
    """The digest an argument names, if it names one: `sha256:…` or `<repository>@sha256:…`."""
    if "@" in image:
        return image.split("@", 1)[1]
    return image if image.startswith("sha256:") else None


def _family(lines: list[dict], wanted: set[str]) -> set[str]:
    """`wanted`, its ancestors and its descendants by `source` and `rebuilt`: a rebuild brings
    its source (the first gate), a source its rebuilds; never a rebuild's siblings."""

    def closure(up: bool) -> set[str]:
        found = set(wanted)
        while True:
            grown = set(found)
            for l in lines:
                if up and l["digest"] in found and l.get("source"):
                    grown.add(l["source"])  # a held image's source
                if not up and l.get("source") in found:
                    grown.add(l["digest"])  # a source's rebuild
                if not up and l["digest"] in found and l.get("rebuilt"):
                    grown.add(l["rebuilt"])  # the rebuild a closing line refused
            if grown == found:
                return found
            found = grown

    return closure(up=True) | closure(up=False)


def select(
    lines: list[dict],
    image: str | None = None,
    states: set[str] | None = None,
    since: date | None = None,
) -> list[dict]:
    """The lines on an image and its rebuild family, in a state, from a UTC day on."""
    if image is not None:
        digest = digest_of(image)
        # ponytail: exact match only; a short reference could name another repository
        wanted = (
            {digest}
            if digest
            else {l["digest"] for l in lines if l.get("ref") == image}
        )
        family = _family(lines, wanted)
        lines = [l for l in lines if l["digest"] in family]
    if states is not None:
        lines = [l for l in lines if l["state"] in states]
    if since is not None:
        day = since.isoformat()
        lines = [l for l in lines if l["ts"][:10] >= day]
    return lines


def suggest(lines: list[dict], image: str) -> list[str]:
    """Full references in the journal that end with `/<image>`: a hint, never a match."""
    return sorted({l["ref"] for l in lines if l.get("ref", "").endswith("/" + image)})


def groups(lines: list[dict]) -> dict[tuple[str, str], list[dict]]:
    """(policy, digest) -> its lines, groups in the order of their first line."""
    out: dict[tuple[str, str], list[dict]] = {}
    for line in lines:
        out.setdefault((line["policy"], line["digest"]), []).append(line)
    return out


def unsigned(line: dict) -> bool:
    """A decision uske did not take (another state, or a reopening), with nobody named for it.
    A placement line repeats its decision's state, and decides nothing."""
    if line.get("placed"):
        return False
    by_hand = line["state"] not in STATES or line.get("reason") == "uske/reopened"
    return by_hand and "arbitration" not in line


def marks(line: dict) -> list[str]:
    """The labels a line carries in the renderings: backdated, unsigned."""
    return [
        mark
        for mark, on in (
            ("backdated", line.get("backdated")),
            ("no arbitration", unsigned(line)),
        )
        if on
    ]


def extras(line: dict) -> list[str]:
    """`source`, `rebuilt` and every key uske does not write, as `key: value`, in file order."""
    return [
        f"{k}: {v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)}"
        for k, v in line.items()
        if k in ("source", "rebuilt") or (k not in WRITTEN and k not in ADDED)
    ]


def _flat(text: str) -> str:
    return text.replace("\r", " ").replace("\n", " ")


def render_text(lines: list[dict]) -> str:
    """Render the lines as plain text, one block per (policy, digest), one value per line."""
    blocks = []
    for (policy, digest), group in groups(lines).items():
        out = [f"== {policy} · {_flat(group[0].get('ref', '—'))} · {_flat(digest)}"]
        for line in group:
            head = f"{line['ts']}  {_flat(line['state'])}  {_flat(line.get('reason') or '—')}"
            out.append(head + "".join(f"  [{m}]" for m in marks(line)))
            out.extend(
                f"    {k}: {_flat(line[k])}"
                for k in ("run", "ruleset", "report")
                if k in line
            )
            out.extend(f"    {_flat(e)}" for e in extras(line))
        blocks.append("\n".join(out))
    return "\n\n".join(blocks)


def _cell(text: str) -> str:
    return text.replace("\r", " ").replace("\n", " ").replace("|", "\\|")


def _report(path: str | None) -> str:
    """The report cell: a path on the volume is named as such, since the ticket's reader cannot
    open it; a relative path is a file next to the journal (a repository of results)."""
    if path is None:
        return ""
    return f"`{path}` (volume uske-results)" if path.startswith("/") else f"`{path}`"


def _run_label(run: str) -> str:
    """A run is an id, or the URL of its page: the label is the id, the URL's last segment."""
    if run.startswith(("http://", "https://")):
        return run.rstrip("/").rsplit("/", 1)[-1]
    return run


def _period(line: dict) -> str:
    """The timeline period of a line: its screening, else its UTC minute."""
    if "run" in line:
        return f"run {_run_label(line['run'])}"
    return f"{line['ts'][:10]} {line['ts'][11:16]}"


def _run_cell(run: str | None) -> str:
    if run is None:
        return ""
    label = _run_label(run)
    return f"[{label}]({run})" if label != run else run


# a colour per state, from the SNCF Holding design tokens (WCS, `.sncf-holding`): the semantic
# success, warning, critical and information colours where they exist, neutral and parme
# otherwise. Each is (fill, label): a light fill takes a dark label.
DARK, WHITE = "#121212", "#ffffff"  # neutral-900, and white
COLOURS = {
    "direct-placement": ("#00b388", DARK),  # success: vert-500
    "remediation-required": ("#daaa00", DARK),  # warning: ambre-500
    "rejected": ("#c80e0e", WHITE),  # critical: critical-500
    "inconclusive": ("#747678", WHITE),  # neutral-600
    "placed-by-exception": ("#002d51", WHITE),  # information: bleu-800
    "abandoned": ("#121212", WHITE),  # neutral-900
}
OTHER_COLOUR = ("#6558b1", WHITE)  # parme-500


def _sections(group: list[dict]) -> list[tuple[str, str, list[str]]]:
    """(period, state, reasons) in file order: one section per screening and state, the UTC
    minute standing in for a line without a run (SDR-0018). A backdated line keeps its place."""
    sections: list[tuple[str, str, list[str]]] = []
    for line in group:
        reason = line.get("reason") or "—"
        reason += "".join(f" ({m})" for m in marks(line))
        key = (_period(line), line["state"])
        if sections and sections[-1][:2] == key:
            sections[-1][2].append(reason.translate(MERMAID))
        else:
            sections.append((*key, [reason.translate(MERMAID)]))
    return sections


def _colours(states: list[str]) -> str:
    """The init directive that paints section i in the colour of its state."""
    # ponytail: Mermaid has 12 section colours (cScale0-11); a 13th section reuses the first
    variables = {}
    for i, state in enumerate(states[:12]):
        fill, label = COLOURS.get(state, OTHER_COLOUR)
        variables[f"cScale{i}"] = fill
        variables[f"cScaleLabel{i}"] = label
    init = {"theme": "default", "themeVariables": variables}
    return f"%%{{init: {json.dumps(init)}}}%%"


def render_md(lines: list[dict]) -> str:
    """Render the lines as Markdown: a Mermaid timeline and a table per (policy, digest)."""
    blocks = []
    for (policy, digest), group in groups(lines).items():
        ref = group[0].get("ref", "—")
        out = [
            f"## {policy} · {_flat(ref)}",
            "",
            f"`{digest}`",
            "",
        ]
        sections = _sections(group)
        out += ["```mermaid", _colours([state for _, state, _ in sections]), "timeline"]
        out.append(f"    title {ref.translate(MERMAID)}")
        for period, state, reasons in sections:
            out.append(f"    section {period.translate(MERMAID)}")
            out.append(f"        {state.translate(MERMAID)} : " + " : ".join(reasons))
        out += ["```", "", "| ts | run | state | reason | ruleset | report | details |"]
        out.append("| --- | --- | --- | --- | --- | --- | --- |")
        for line in group:
            cells = [
                line["ts"],
                _run_cell(line.get("run")),
                line["state"],
                line.get("reason") or "—",
                line.get("ruleset", ""),
                _report(line.get("report")),
                "; ".join(extras(line) + marks(line)),
            ]
            out.append("| " + " | ".join(_cell(str(c)) for c in cells) + " |")
        blocks.append("\n".join(out))
    return "\n\n".join(blocks)
