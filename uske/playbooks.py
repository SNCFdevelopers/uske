"""The track picks the rule set (D-21), by file name: `<playbooks>/<track>.yaml`.

uske knows no track: a repository adds one by adding its file. What uske reads in a playbook is
the `id` of its tiers and the rules tagged `curable`; the schema stays `regis`'s to check.
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, ValidationError

from uske.gate import first_error
from uske.outcomes import RENAMED_TIERS, TIERS

# a label value becomes a file name: never a path (`../x`)
TRACK = re.compile(r"[a-z0-9][a-z0-9-]*")
TIER_IDS = frozenset(TIERS)
CURABLE = "curable"


class PlaybookError(Exception):
    """A playbooks directory uske cannot route to: a technical failure."""


class _Regis(BaseModel):
    model_config = ConfigDict(strict=True, extra="allow")


# regis's playbook, as far as uske reads it (ADR-0005: pydantic at the boundary). The rest is
# regis's to check. tests/test_contracts.py checks every field below against a copy of regis's
# published playbook/v1alpha1/playbook.schema.json.
class PlaybookRule(_Regis):
    slug: str | None = None
    provider: str | None = None
    criterion: str | None = None
    tags: list[str] = []


class PlaybookTier(_Regis):
    name: str
    id: str | None = None


class PlaybookSpec(_Regis):
    tiers: list[PlaybookTier] = []
    rules: list[PlaybookRule] = []


class Playbook(_Regis):
    kind: Literal["Playbook"]
    spec: PlaybookSpec


def parse(document: object, where: str) -> Playbook:
    """A playbook uske can classify with: the shape it reads, and a known `id` on every tier."""
    try:
        playbook = Playbook.model_validate(document)
    except ValidationError as exc:
        raise PlaybookError(f"{where}: not a Playbook: {first_error(exc)}") from exc
    for tier in playbook.spec.tiers:
        if tier.id in TIER_IDS:
            continue
        if tier.id in RENAMED_TIERS:
            raise PlaybookError(
                f"{where}: tier {tier.name!r} has id {tier.id!r}, "
                f"now named {RENAMED_TIERS[tier.id]!r}"
            )
        raise PlaybookError(
            f"{where}: tier {tier.name!r} has no id among {', '.join(sorted(TIER_IDS))}"
        )
    return playbook


def load(path: Path) -> Playbook:
    """Read and parse one playbook file."""
    try:
        document = yaml.safe_load(path.read_text())
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as exc:
        raise PlaybookError(f"{path.name}: {exc}") from exc
    return parse(document, path.name)


def resolve(track: str | None, playbooks_dir: str | Path) -> Path | None:
    """The playbook for `track`, or None: a track without its file is never evaluated."""
    if not track or not TRACK.fullmatch(track):
        return None
    root = Path(playbooks_dir).resolve()
    path = (root / f"{track}.yaml").resolve()
    return path if path.is_relative_to(root) and path.is_file() else None


def fingerprint(raw: bytes | None) -> str:
    """The `ruleset` a journal line carries: the playbook's content, or `none` without one."""
    return "none" if raw is None else "sha256:" + hashlib.sha256(raw).hexdigest()


def curable(playbook: Playbook) -> frozenset[str]:
    """Slugs of the rules a remediation can fix: those the playbook tags `curable`."""
    return frozenset(
        r.slug for r in playbook.spec.rules if r.slug is not None and CURABLE in r.tags
    )


def check(playbooks_dir: str | Path) -> None:
    """Refuse, before anything is judged, a directory whose playbooks uske could not classify."""
    root = Path(playbooks_dir)
    if not root.is_dir():
        raise PlaybookError(f"{root}: not a directory")
    for path in sorted(root.glob("*.yaml")):
        load(path)
