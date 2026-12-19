"""The GitHub Issues adapter: one issue per (owner, policy) listing the images in quarantine.

It receives uske's journal events (ADR-0033), from `notify` over HTTP or by reading a journal, and
keeps one issue per owner and policy up to date: opened at the first image in quarantine, updated
on each decision, closed when none is left. The issue carries its own state in hidden comments,
so the adapter keeps nothing between two calls and a resent event changes nothing.
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from uske import events

UNOWNED = "(unowned)"
API = "https://api.github.com"
ROWS = 200  # rows shown in an issue; the hidden state keeps every image
REPO = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
MARK = re.compile(r"<!-- uske:issue (\{.*?\}) -->")
STATE = re.compile(r"<!-- uske:state (\{.*?\}) -->", re.DOTALL)
GUIDE = "https://github.com/SNCFdevelopers/uske/blob/main/docs/how-to/operate.md#close-or-reopen-an-image-by-hand"


class AdapterError(Exception):
    """GitHub refused a call, or the adapter's configuration cannot be used."""


class Config(BaseModel):
    """The adapter's configuration file (ADR-0005: pydantic at the boundary)."""

    model_config = ConfigDict(extra="forbid")

    default_repository: str = Field(description="owner/name, for an owner not listed")
    repositories: dict[str, str] = Field(
        default_factory=dict,
        description="Backstage entity ref of an owner -> owner/name of its repository",
    )
    states: list[str] = Field(
        default_factory=lambda: ["quarantine"],
        min_length=1,
        description="the states an issue lists; any other state takes an image off",
    )
    reports_url: str | None = Field(
        default=None,
        description="URL a report's journal-relative path is appended to; absent, the path",
    )
    label: str = Field(default="uske", min_length=1)

    @field_validator("default_repository")
    @classmethod
    def _repo(cls, value: str) -> str:
        if not REPO.match(value):
            raise ValueError(f"expected owner/name, got {value!r}")
        return value

    @field_validator("repositories")
    @classmethod
    def _repos(cls, value: dict[str, str]) -> dict[str, str]:
        for owner, repo in value.items():
            if not REPO.match(repo):
                raise ValueError(f"{owner}: expected owner/name, got {repo!r}")
        return value

    def repository(self, owner: str) -> str:
        return self.repositories.get(owner, self.default_repository)


def load_config(path: str | Path) -> Config:
    try:
        raw = yaml.safe_load(Path(path).read_text("utf-8"))
        return Config.model_validate(raw)
    except (OSError, yaml.YAMLError) as exc:
        raise AdapterError(f"{path}: {exc}") from exc
    except ValidationError as exc:
        first = exc.errors()[0]
        where = ".".join(str(p) for p in first["loc"])
        raise AdapterError(f"{path}: {where}: {first['msg']}") from exc


def policy_of(source: str) -> str:
    return source.rsplit("/policies/", 1)[-1]


@dataclass
class Tracked:
    """One issue's subject and state: the last event seen on each image, and those it lists."""

    source: str
    owner: str
    seen: dict[str, str] = field(
        default_factory=dict
    )  # digest -> time of its last event
    images: dict[str, dict] = field(
        default_factory=dict
    )  # digest -> what the issue lists

    @classmethod
    def parse(cls, body: str) -> Tracked | None:
        mark, state = MARK.search(body or ""), STATE.search(body or "")
        if not mark:
            return None
        key = json.loads(mark.group(1))
        saved = json.loads(state.group(1)) if state else {}
        return cls(
            key["source"], key["owner"], saved.get("seen", {}), saved.get("images", {})
        )

    def apply(self, event: dict, states: list[str]) -> bool:
        """Take one event into account; True when it changed what the issue holds."""
        digest, time = event["subject"], event["time"]
        if self.seen.get(digest, "") > time:
            return False  # an older event, resent: the image already moved on
        data = event["data"]
        before = (self.seen.get(digest), self.images.get(digest))
        self.seen[digest] = time
        if data.get("state") in states:
            keep = ("state", "ref", "reason", "report")
            self.images[digest] = {"time": time} | {
                k: data[k] for k in keep if k in data
            }
        else:
            self.images.pop(digest, None)
        return before != (self.seen.get(digest), self.images.get(digest))


def title(t: Tracked) -> str:
    n = len(t.images)
    image = "image" if n == 1 else "images"
    return (
        f"uske: {n} {image} in quarantine for {t.owner}, policy {policy_of(t.source)}"
    )


def _cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


def body(t: Tracked, config: Config) -> str:
    policy = policy_of(t.source)
    mark = json.dumps({"source": t.source, "owner": t.owner}, sort_keys=True)
    out = [
        f"<!-- uske:issue {mark} -->",
        (
            f"uske keeps this issue up to date. It lists the images of policy `{policy}` "
            f"owned by `{t.owner}` that are in {' or '.join(f'`{s}`' for s in config.states)}."
        ),
        "It is closed when none is left.",
        "",
    ]
    rows = sorted(t.images.items(), key=lambda kv: (kv[1]["time"], kv[0]))
    if rows:
        out += [
            "| Image | Digest | State | Reason | Since | Report |",
            "| --- | --- | --- | --- | --- | --- |",
        ]
        for digest, img in rows[:ROWS]:
            report = img.get("report")
            if report and config.reports_url:
                report = f"[report]({config.reports_url.rstrip('/')}/{report})"
            elif report:
                report = f"`{report}`"
            out.append(
                f"| `{_cell(img.get('ref', '?'))}` | `{digest}` | {img.get('state', '')} | "
                f"{_cell(img.get('reason', ''))} | {img['time']} | {report or ''} |"
            )
        if len(rows) > ROWS:
            out.append(
                f"\nAnd {len(rows) - ROWS} more: `uske decisions --state quarantine`."
            )
        digest, img = rows[0]
        ref = img.get("ref", "<ref>")
        reopen = {
            "ts": "<now, UTC>",
            "ref": ref,
            "digest": digest,
            "state": "inconclusive",
            "ruleset": "none",
            "reason": "uske/reopened",
        }
        exception = {
            "ts": "<now, UTC>",
            "ref": ref,
            "digest": digest,
            "state": "placed-by-exception",
            "ruleset": "none",
            "arbitration": {"by": "<who decided>", "why": "<why>"},
        }
        out += [
            "",
            "### What to do",
            "",
            (
                "Fix the cause the report names, then reopen the image so the next screening "
                "judges it again. Or record an exception. Either way, merge one line into the "
                "policies repository, in the file named after the policy file with "
                f"`.journal.jsonl` ([guide]({GUIDE})). For the first image:"
            ),
            "",
            "```json",
            json.dumps(reopen, ensure_ascii=False),
            json.dumps(exception, ensure_ascii=False),
            "```",
        ]
    else:
        out.append("No image is left.")
    state = json.dumps(
        {"seen": t.seen, "images": t.images}, sort_keys=True, separators=(",", ":")
    )
    out += ["", f"<!-- uske:state {state} -->", ""]
    return "\n".join(out)


Request = Callable[[str, str, dict | None], object]


def http_request(token: str, api: str = API, timeout: int = 30) -> Request:
    def request(method: str, path: str, payload: dict | None = None):
        data = json.dumps(payload).encode() if payload is not None else None
        req = urllib.request.Request(
            api.rstrip("/") + path,
            data=data,
            method=method,
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
                "User-Agent": "uske",
                **({"Content-Type": "application/json"} if data else {}),
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as response:
                text = response.read()
        except urllib.error.HTTPError as exc:
            raise AdapterError(f"GitHub {method} {path}: HTTP {exc.code}") from None
        except (urllib.error.URLError, OSError) as exc:
            raise AdapterError(
                f"GitHub {method} {path}: {getattr(exc, 'reason', exc)}"
            ) from None
        return json.loads(text) if text else None

    return request


class GitHubIssues:
    """Applies events to the issues of the configured repositories."""

    def __init__(self, config: Config, request: Request):
        self.config, self.request = config, request
        # The issues this adapter wrote, as it wrote them. GitHub's issue list lags a write by
        # seconds: without this, a second request right after the first opens a second issue.
        self.known: dict[str, dict[tuple[str, str], dict]] = {}

    def _issues(self, repo: str) -> dict[tuple[str, str], dict]:
        """The repository's uske issues, open or closed, by (source, owner)."""
        found: dict[tuple[str, str], dict] = {}
        page = 1
        while True:
            batch = self.request(
                "GET",
                f"/repos/{repo}/issues?labels={self.config.label}&state=all"
                f"&per_page=100&page={page}",
                None,
            )
            for issue in batch or []:
                tracked = (
                    None
                    if "pull_request" in issue
                    else Tracked.parse(issue.get("body"))
                )
                key = tracked and (tracked.source, tracked.owner)
                # should two issues carry one key, an open one wins, then the most recent
                rank = (issue.get("state") == "open", issue["number"])
                if key and (
                    key not in found
                    or rank > (found[key].get("state") == "open", found[key]["number"])
                ):
                    found[key] = issue
            if not batch or len(batch) < 100:
                return found
            page += 1

    def apply(self, received: Iterable[dict]) -> list[dict]:
        """Apply the events, in order; what changed on GitHub, one entry per issue touched."""
        groups: dict[tuple[str, str, str], list[dict]] = {}
        for event in received:
            for owner in event["data"].get("owners") or [UNOWNED]:
                repo = self.config.repository(owner)
                groups.setdefault((repo, event["source"], owner), []).append(event)
        cache: dict[str, dict] = {}
        out = []
        for (repo, source, owner), todo in groups.items():
            if repo not in cache:
                cache[repo] = {**self._issues(repo), **self.known.get(repo, {})}
            issue = cache[repo].get((source, owner))
            tracked = Tracked.parse(issue["body"]) if issue else Tracked(source, owner)
            changed = False
            for event in todo:
                changed = tracked.apply(event, self.config.states) or changed
            done = self._sync(repo, issue, tracked, changed)
            if done:
                cache[repo][(source, owner)] = done["issue"]
                self.known.setdefault(repo, {})[(source, owner)] = done["issue"]
                out.append(done["report"])
        return out

    def _sync(
        self, repo: str, issue: dict | None, t: Tracked, changed: bool
    ) -> dict | None:
        want_open = bool(t.images)
        if issue is None:
            if not want_open:
                return None  # nothing to say, and no issue to say it in
            made = self.request(
                "POST",
                f"/repos/{repo}/issues",
                {
                    "title": title(t),
                    "body": body(t, self.config),
                    "labels": [self.config.label],
                },
            )
            return {
                "issue": made,
                "report": {
                    "repository": repo,
                    "issue": made["number"],
                    "action": "opened",
                },
            }
        is_open = issue.get("state") == "open"
        if not changed and is_open == want_open:
            return None
        patch: dict = {"title": title(t), "body": body(t, self.config)}
        if is_open != want_open:
            patch["state"] = "open" if want_open else "closed"
            if not want_open:
                patch["state_reason"] = "completed"
        updated = self.request(
            "PATCH", f"/repos/{repo}/issues/{issue['number']}", patch
        )
        action = (
            {True: "reopened", False: "closed"}[want_open]
            if "state" in patch
            else "updated"
        )
        return {
            "issue": updated or {**issue, **patch},
            "report": {"repository": repo, "issue": issue["number"], "action": action},
        }


def check(event: object) -> dict:
    """A journal event, or AdapterError: the adapter reads only what uske writes."""
    try:
        events.Event.model_validate(event)
    except ValidationError as exc:
        first = exc.errors()[0]
        where = ".".join(str(p) for p in first["loc"])
        raise AdapterError(
            f"not a uske journal event: {where}: {first['msg']}"
        ) from None
    return event  # type: ignore[return-value]
