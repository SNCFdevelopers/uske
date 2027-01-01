"""Which placed images a pass analyzes again, over every policy (`uske renew`).

A verdict has no expiry field: its reader refuses one older than it tolerates. Each pass takes the
images whose analysis is older than an age the operator sets, oldest first, up to a limit for the
whole fleet: a limit per policy would spread nothing over thousands of small policies.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from pathlib import Path

from uske import journal, playbooks, policies, standing

TS = "%Y-%m-%dT%H:%M:%SZ"
UNITS = {"d": "days", "h": "hours", "m": "minutes", "s": "seconds"}


def before(age: str, now: datetime) -> str:
    """The date, as the journal writes it, `age` before `now`: `20d`, `12h`, as knock writes it."""
    found = re.fullmatch(r"([0-9]+)([dhms])", age)
    if not found or not int(found[1]):
        raise ValueError(f"{age!r} is not an age such as 20d, 12h or 30m")
    try:
        return (now - timedelta(**{UNITS[found[2]]: int(found[1])})).strftime(TS)
    except OverflowError as exc:
        raise ValueError(f"{age!r} is too long") from exc


def plan(
    found: list[policies.Policy],
    store: journal.DirStore | journal.S3Store,
    playbooks_dir: Path,
    before: str,
    limit: int,
) -> tuple[dict, list[str]]:
    """(the images of this pass, per policy, and what is left; what an operator should know).

    `oldest` is the oldest analysis among the images due: near the age readers tolerate, the limit
    is too low or the passes too rare."""
    owed, problems, unreadable = [], [], []
    for policy in found:
        try:
            images = standing.to_renew(store.read(policy.name), before)
        except (journal.JournalError, OSError) as exc:  # this policy's, not the others'
            problems.append(f"{policy.name}: {exc}")
            unreadable.append(policy.name)
            continue
        if images and playbooks.resolve(policy.track, playbooks_dir) is None:
            problems.append(
                f"{policy.name}: track {policy.track!r} names no playbook, "
                f"{len(images)} image(s) not renewed"
            )
            continue
        owed += [(image, policy) for image in images]
    owed.sort(key=lambda o: (o[0].attempted_at, o[0].image.digest))
    chosen: dict[str, dict] = {}
    for image, policy in owed[:limit]:
        item = chosen.setdefault(
            policy.name, {"name": policy.name, "path": str(policy.path), "digests": []}
        )
        item["digests"].append(image.image.digest)
    dates = [o[0].analyzed_at for o in owed if o[0].analyzed_at]
    return {
        # one string, not a list: it travels as a Workflow parameter
        "policies": [
            {**item, "digests": ",".join(item["digests"])} for item in chosen.values()
        ],
        "due": len(owed),
        "selected": min(len(owed), limit),
        "oldest": min(dates, default=None),
        "unreadable": unreadable,
    }, problems


def targets(lines: list[dict], digests: list[str]) -> list[dict]:
    """What regis analyzes for `digests`, those still placed: the placed image, by digest."""
    # every placed image nobody decided on: `digests` was chosen by age already
    found = {r.image.digest: r for r in standing.to_renew(lines, before="9")}
    return [
        {
            "ref": r.ref,
            "digest": digest,
            "target": f"{r.image.destination}@{digest}",
            "key": digest.split(":")[-1][:16],
            "source": r.image.source,
        }
        for digest in digests
        if (r := found.get(digest))
    ]
