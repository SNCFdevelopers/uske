"""Turn a `regis` report into one of four outcomes, failing closed (D-23)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from typing import TYPE_CHECKING, Literal

from pydantic import BaseModel, ConfigDict, ValidationError

if TYPE_CHECKING:
    from uske.playbooks import Playbook


class Outcome(StrEnum):
    DIRECT_PLACEMENT = "direct-placement"
    REMEDIATION_REQUIRED = "remediation-required"
    REJECTED = "rejected"
    INCONCLUSIVE = "inconclusive"


# Tier `id` -> outcome: the playbook's own names are labels for humans, in any language.
# inconclusive is no tier: it says an evaluation did not finish (D-23).
TIERS = {
    o.value: o
    for o in (
        Outcome.DIRECT_PLACEMENT,
        Outcome.REMEDIATION_REQUIRED,
        Outcome.REJECTED,
    )
}

# A tier `id`, and the outcome it names, renamed since: a playbook or a line written by hand
# that still uses it is refused with its new name.
RENAMED_TIERS = {
    "transformation-required": Outcome.REMEDIATION_REQUIRED.value,
    "quarantine": Outcome.REJECTED.value,
}


# The state a person writes to place an image despite its verdict.
EXCEPTION = "placed-by-exception"
# what an exception's `arbitration` must say, and what each key means
ARBITRATION = {"by": "who decided", "reason": "why"}


def missing_arbitration(line: dict) -> list[str]:
    """What a line's `arbitration` leaves out: the person, the rationale, or both."""
    given = line.get("arbitration") or {}
    return [
        f"arbitration.{key} ({meaning})"
        for key, meaning in ARBITRATION.items()
        if not isinstance(given.get(key), str) or not given[key].strip()
    ]


class _Regis(BaseModel):
    model_config = ConfigDict(strict=True, extra="allow")


# regis's report, as far as uske reads it (ADR-0005: pydantic at the boundary). The published
# schemas are regis's report/report.schema.json and playbook/result.schema.json;
# tests/test_contracts.py checks every field below against a copy of them.
class RuleVerdict(_Regis):
    slug: str
    passed: bool
    status: Literal["passed", "failed", "incomplete", "error"]
    level: str | None = None

    @property
    def critical(self) -> bool:
        return (self.level or "").lower() == "critical"

    @property
    def incomplete(self) -> bool:
        return self.status == "incomplete"


class PlaybookResult(_Regis):
    tier_id: str | None = None
    rules: list[RuleVerdict] = []


class Report(_Regis):
    playbooks: list[PlaybookResult] = []


def criteria(playbook: Playbook) -> dict[str, str]:
    """slug -> `provider/criterion`: the report carries the slug, not the provider."""
    return {
        r.slug: f"{r.provider}/{r.criterion}"
        for r in playbook.spec.rules
        if r.slug is not None
    }


def _result(report: dict | None) -> PlaybookResult | str:
    """The first playbook result of `report`, or the reason there is none to read."""
    if report is None:
        return "regis/no-report"
    try:
        results = Report.model_validate(report).playbooks
    except ValidationError:
        return "regis/invalid-report"
    return results[0] if results else "regis/no-verdict"


def classify(
    report: dict | None, playbook: Playbook, regis_exit: int = 0
) -> tuple[Outcome, str | None]:
    """(outcome, reason). Anything short of a known tier on a complete evaluation is inconclusive."""
    if regis_exit != 0:
        return Outcome.INCONCLUSIVE, f"regis/exit-{regis_exit}"
    result = _result(report)
    if isinstance(result, str):
        return Outcome.INCONCLUSIVE, result
    names = criteria(playbook)

    def reason(rule: RuleVerdict) -> str:
        return names.get(rule.slug, rule.slug)

    critical = [r for r in result.rules if r.critical]
    incomplete = next((r for r in critical if r.incomplete), None)
    if incomplete:
        return Outcome.INCONCLUSIVE, reason(incomplete)

    outcome = TIERS.get(result.tier_id or "")
    if outcome is None:
        return Outcome.INCONCLUSIVE, "regis/unknown-tier"
    if outcome is Outcome.DIRECT_PLACEMENT:
        return outcome, None
    failed = next((r for r in critical if not r.passed), None)
    if failed is None:
        # nothing critical failed: if a rule did not finish, the better tier was missed on it,
        # and an evaluation that did not conclude decides nothing (D-23)
        unfinished = next((r for r in result.rules if r.incomplete), None)
        if unfinished:
            # its own reason: the same slug under inconclusive also means a critical rule did
            # not finish, and the reader must tell the two apart
            return Outcome.INCONCLUSIVE, BETTER_TIER_MISSED + reason(unfinished)
    return outcome, reason(failed) if failed else None


def classify_standing(
    report: dict | None, playbook: Playbook
) -> tuple[Outcome, str | None]:
    """`classify`, for an image already placed, whose kept report the playbook is replayed on.

    A playbook that reads a new analyzer leaves rules unfinished on an older report. Nothing is
    decided on a doubt: the verdict in force stays. But a critical rule that did fail, on a tier
    that refuses, refuses the image whatever else is unfinished: otherwise the accepted verdict
    would stand against a certain failure. At admission `classify` can wait: nothing is placed.
    A rule in error is a doubt too: it was not computed."""
    outcome, why = classify(report, playbook)
    result = _result(report)
    if isinstance(result, str):
        return outcome, why
    critical = [r for r in result.rules if r.critical]
    unfinished = next(
        (r for r in critical if r.status in ("incomplete", "error")), None
    )
    if unfinished is None:
        return outcome, why
    names = criteria(playbook)
    failed = next((r for r in critical if r.status == "failed"), None)
    tier = TIERS.get(result.tier_id or "")
    if failed and tier not in (None, Outcome.DIRECT_PLACEMENT):
        return tier, names.get(failed.slug, failed.slug)
    return Outcome.INCONCLUSIVE, names.get(unfinished.slug, unfinished.slug)


def analyzed_at(report: dict | None) -> str | None:
    """When regis analyzed the image, in the journal's format; None when the report does not say."""
    request = (report or {}).get("request")
    stamp = request.get("timestamp") if isinstance(request, dict) else None
    try:
        found = datetime.fromisoformat(stamp)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    found = found.replace(tzinfo=UTC) if found.tzinfo is None else found.astimezone(UTC)
    return found.strftime("%Y-%m-%dT%H:%M:%SZ")


def repairable(report: dict | None, slugs: frozenset[str]) -> bool:
    """Whether a refusal can be remediated: the tier is `remediation-required` (never
    `rejected`: the playbook said nothing repairs it), at least one failed rule is curable,
    and every failed critical rule is. An unfinished rule is not a failure here; classify has
    already made an incomplete critical rule inconclusive (D-23)."""
    if not slugs:
        return False
    result = _result(report)
    if isinstance(result, str):
        return False
    if TIERS.get(result.tier_id or "") is not Outcome.REMEDIATION_REQUIRED:
        return False
    failed = [r for r in result.rules if not r.passed and not r.incomplete]
    critical = {r.slug for r in failed if r.critical}
    return any(r.slug in slugs for r in failed) and critical <= slugs


@dataclass(frozen=True)
class Reason:
    """One reason as the journal writes it; `<...>` marks a part filled in when written."""

    code: str
    states: tuple[Outcome, ...]
    meaning: str  # documentation, so English (SDR-0022): docs/reference/reasons.md is built from it
    action: str


BETTER_TIER_MISSED = "uske/better-tier-missed:"
HOW = "[`docs/explanation/how-it-works.md`](../explanation/how-it-works.md#rebuilds-and-repairs)"  # where reopening a source is shown

# Every reason uske writes. tests/test_reasons.py fails on a reason literal missing here.
REASONS = (
    Reason(
        "<provider>/<criterion>",
        (Outcome.REJECTED, Outcome.REMEDIATION_REQUIRED),
        "The first critical rule of the playbook that failed. It is the first cause, not the "
        "only one: the report lists them all.",
        "Read the rule in the report, and its definition in the `regis` rules reference "
        "(`docs/reference/rules`).",
    ),
    Reason(
        "<provider>/<criterion>",
        (Outcome.INCONCLUSIVE,),
        "A critical rule did not finish: a tool failed, or some data was missing. Nothing is "
        "decided about the image (D-23).",
        "Read in the report why the rule is `incomplete`. The next screening judges it again.",
    ),
    Reason(
        BETTER_TIER_MISSED + "<provider>/<criterion>",
        (Outcome.INCONCLUSIVE,),
        "No critical rule failed, but this non-critical rule did not finish: the image may "
        "have missed a better tier. An evaluation that does not conclude decides nothing "
        "(D-23).",
        "Read in the report why the rule is `incomplete`. The image may be sound; the next "
        "screening judges it again.",
    ),
    Reason(
        "regis/exit-1",
        (Outcome.INCONCLUSIVE,),
        "`regis` failed technically, after Argo's retries. This is not a verdict on the image.",
        "Read the logs of the workflow's `regis` step.",
    ),
    Reason(
        "regis/exit-3",
        (Outcome.INCONCLUSIVE,),
        "The call to `regis` was malformed: the metadata does not satisfy a schema the "
        "playbook declares. This is not a verdict on the image.",
        "Fix the playbook or the metadata; the report lists the failing fields.",
    ),
    Reason(
        "regis/exit-<N>",
        (Outcome.INCONCLUSIVE,),
        "`regis` stopped on another code (2: command line rejected).",
        "Read the logs of the workflow's `regis` step.",
    ),
    Reason(
        "regis/no-report",
        (Outcome.INCONCLUSIVE,),
        "`regis` left no readable report.",
        "Read the logs of the `regis` step, then check the work volume.",
    ),
    Reason(
        "regis/invalid-report",
        (Outcome.INCONCLUSIVE,),
        "The report does not match the shape `regis` publishes for it "
        "(`report.schema.json`): a verdict uske cannot read is no verdict.",
        "Check that the `regis` version the workflow runs is one uske reads; the screening "
        "logs show the report's path.",
    ),
    Reason(
        "regis/no-verdict",
        (Outcome.INCONCLUSIVE,),
        "The report holds no playbook result.",
        "Check that the workflow passes a playbook to `regis`.",
    ),
    Reason(
        "regis/unknown-tier",
        (Outcome.INCONCLUSIVE,),
        "The tier returned carries no `id`, or one `uske` does not know: "
        + ", ".join(f"`{tier_id}`" for tier_id in TIERS)
        + ". The tier's `name` is a label and is never read.",
        "Give the playbook's tier this `id`, and check that `regis` writes `tier_id` in its "
        "report.",
    ),
    Reason(
        "uske/unknown-track",
        (Outcome.INCONCLUSIVE,),
        "The policy names a track with no known playbook: the image was not evaluated (D-21).",
        "Add the playbook for this track, or fix the policy's track.",
    ),
    Reason(
        "uske/remediation-refused",
        (Outcome.REJECTED,),
        "Closing line on the source: its remediated image was judged and refused. One attempt "
        "per source; this is not a new verdict on the source (SDR-0016).",
        "The line's `rebuilt` key is the digest of the refused image: `uske decisions` on the "
        "source shows that image's line and report. A changed playbook or track reopens the "
        "source. To try again under the same playbook, append a `uske/reopened` line by hand, "
        "as " + HOW + " shows.",
    ),
    Reason(
        "uske/transformation-refused",
        (Outcome.REJECTED,),
        "Closing line on a sound source: the image its transform built (a step that alters "
        "behavior, held without a remediation order) was judged and refused. The transform "
        "is at fault, not the source: the line keeps the refused `transform_version`.",
        "Fix the import's `transform:` in the policy. The next screening whose plan carries "
        "another transform version builds and judges the image again, and so does the next "
        "one after the playbook or the track changes; until then the operation is withheld.",
    ),
    Reason(
        "uske/rebuild-refused",
        (Outcome.REJECTED,),
        "Older closing line, written before remediation on order: the source's rebuilt image "
        "was judged and refused (SDR-0016). New lines say `uske/remediation-refused`.",
        "The line's `rebuilt` key is the digest of the refused image: `uske decisions` on the "
        "source shows that image's line and report. To try again, reopen the source, as "
        + HOW
        + " shows.",
    ),
    Reason(
        "uske/remediation-undeclared",
        (Outcome.REJECTED,),
        "The track made the source repairable, but the policy's import declares no "
        "`remediate:` step: `knock` held the operation back.",
        "Declare `remediate:` in the policy, then reopen the source ("
        + HOW
        + "); or remove the rule's `curable` tag from the track's playbook, which reopens it.",
    ),
    Reason(
        "uske/no-transit",
        (Outcome.INCONCLUSIVE,),
        "The source needed remediation, but no transit was configured to hold the remediated "
        "image until its verdict: the operation was withdrawn. The screening's copies were "
        "placed.",
        "Name the workflow's transit. The next screening judges the source again.",
    ),
    Reason(
        "uske/report-missing",
        (Outcome.INCONCLUSIVE,),
        "The source was judged, but the regis report of that judgment is not in the results: "
        "knock admits an image only with the report it was judged on, so the operation was "
        "withdrawn. On an image already placed (`standing`), the playbook changed and there is "
        "no report to replay it on: the verdict in force stays.",
        "For a source, nothing: the next screening judges it again and keeps its report. For an "
        "image already placed, nothing either: the next renewal (`uske renew`) analyzes it.",
    ),
    Reason(
        "uske/reopened",
        (Outcome.INCONCLUSIVE,),
        "Line written by hand: someone reopened the source (SDR-0016), as "
        + HOW
        + " shows.",
        "Nothing: the next screening judges it again.",
    ),
    Reason(
        "",
        (Outcome.DIRECT_PLACEMENT, Outcome.REMEDIATION_REQUIRED),
        "No reason. Under `remediation-required`, the tier comes from a playbook condition "
        "that names no failed critical rule.",
        "Nothing for a direct placement; otherwise, read the report.",
    ),
)


def reference() -> str:
    """docs/reference/reasons.md, generated: the page cannot drift from the code."""
    out = [
        "# Journal reasons",
        "",
        "<!-- Generated by `uv run python -m uske.outcomes`. Do not edit by hand. -->",
        "",
        "Every journal line carries a state and, often, a reason. A state is one of the four",
        "outcomes `uske` writes (`direct-placement`, `remediation-required`, `rejected`,",
        "`inconclusive`), or a state a person writes by hand to record a decision `uske` did",
        "not take (`placed-by-exception`, `abandoned`). A reopening is also written by hand,",
        "under `inconclusive` (reason `uske/reopened`).",
        "",
        "Under `inconclusive`, nothing is placed, as for a refusal, but nothing is decided",
        "either: the image is not refused, and the next screening judges it again.",
        "",
        "**Read the state and the reason as a pair**: the same reason does not say the same",
        "thing under two states. `<...>` marks a part filled in when the line is written;",
        "`<provider>/<criterion>` is a playbook rule.",
        "",
        "| Reason | State | What it says | What to do |",
        "| --- | --- | --- | --- |",
    ]
    for r in REASONS:
        code = f"`{r.code}`" if r.code else "*(none)*"
        states = ", ".join(f"`{s.value}`" for s in r.states)
        out.append(f"| {code} | {states} | {r.meaning} | {r.action} |")
    return "\n".join(out) + "\n"


if __name__ == "__main__":  # pragma: no cover
    print(reference(), end="")
