"""Read `MirrorPolicy` files. Nothing about a project, a label or a destination lives in code."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Literal

import yaml
from pydantic import BaseModel, ConfigDict, StringConstraints, ValidationError

TRACK_LABEL = "admission-track"
# metadata.name names files and directories (journal, reports, work): a Kubernetes DNS-1123
# subdomain, so never a path (`../x`) nor a shell word (`a;b`)
NAME = re.compile(r"[a-z0-9]([-a-z0-9.]*[a-z0-9])?")
NAME_MAX = 63  # also a label value on the policy's child Workflow (uske.io/policy)


class PolicyError(Exception):
    """A file that is not a readable MirrorPolicy."""


class _Knock(BaseModel):
    model_config = ConfigDict(strict=True, extra="allow")


# knock's MirrorPolicy, as far as uske reads it (ADR-0005: pydantic at the boundary); the rest
# is knock's to check. tests/test_contracts.py checks every field below against a copy of
# knock's published mirror-policy.schema.json.
class PolicyMetadata(_Knock):
    name: Annotated[
        str, StringConstraints(pattern=f"^{NAME.pattern}$", max_length=NAME_MAX)
    ]
    labels: dict[str, str] = {}


class PolicyDefaults(_Knock):
    owners: list[str] | None = None


class PolicyImport(_Knock):
    owners: list[str] | None = None


class PolicySpec(_Knock):
    defaults: PolicyDefaults | None = None
    imports: list[PolicyImport] = []

    def owners(self) -> list[str]:
        """Every import's owners, in order and once each: an import inherits
        `defaults.owners` and replaces it by declaring its own, as knock stamps
        `io.knock.owners`."""
        default = (self.defaults.owners if self.defaults else None) or []
        found: list[str] = []
        for imp in self.imports:
            for owner in default if imp.owners is None else imp.owners:
                if owner not in found:
                    found.append(owner)
        return found


class MirrorPolicy(_Knock):
    kind: Literal["MirrorPolicy"]
    metadata: PolicyMetadata
    spec: PolicySpec = PolicySpec()


@dataclass(frozen=True)
class Policy:
    name: str
    path: Path
    track: str | None
    document: dict


def load(path: str | Path) -> Policy:
    path = Path(path)
    try:
        doc = yaml.safe_load(path.read_text())
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as exc:
        raise PolicyError(f"{path}: {exc}") from exc
    try:
        meta = MirrorPolicy.model_validate(doc).metadata
    except ValidationError as exc:
        error = exc.errors()[0]
        where = ".".join(str(p) for p in error["loc"])
        if where == "metadata.name" and error["type"] == "string_pattern_mismatch":
            raise PolicyError(
                f"{path}: metadata.name {meta_name(doc)!r} is not a DNS-1123 subdomain "
                "(lowercase letters, digits, '-' and '.', at most 63 characters)"
            ) from exc
        raise PolicyError(
            f"{path}: not a MirrorPolicy: {where + ': ' if where else ''}{error['msg']}"
        ) from exc
    return Policy(meta.name, path, meta.labels.get(TRACK_LABEL), doc)


def meta_name(doc: dict) -> object:
    return (doc.get("metadata") or {}).get("name")


def load_dir(directory: str | Path) -> tuple[list[Policy], list[str]]:
    """Every `*.yaml` under `directory`; unreadable files are reported, never fatal."""
    policies, errors = [], []
    for path in sorted(Path(directory).rglob("*.yaml")):
        try:
            policies.append(load(path))
        except PolicyError as exc:
            errors.append(str(exc))
    return policies, errors


def owners(policy: Policy) -> list[str]:
    """Every import's owners (Backstage entity refs), in order and once each."""
    return PolicySpec.model_validate(policy.document.get("spec") or {}).owners()
