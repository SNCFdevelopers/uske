"""The GitHub Issues adapter: one issue per (owner, policy) listing the images blocked for them.

It receives uske's journal events (ADR-0033), from `notify` over HTTP or by reading a journal.
Each event's state and reason say who must act, and how (`ACTIONS`). The owners get one issue per
policy, in sections by action. What only the operators can fix (a judge that failed, a missing
transit) goes to one issue per policy in the operators' repository, once it has lasted
`inconclusive_after` screenings. An issue opens at its first image and closes when none is left.
It carries its own state in hidden comments, so the adapter keeps nothing between two calls and
a resent event changes nothing.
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
OPERATORS = "(operators)"  # the owner key of the operators' issue

# What a reader must do, by who reads it. The keys are the issue's sections, in this order.
FIX_POLICY, REPLACE, UPSTREAM = "fix-policy", "replace", "upstream"
FIX_SCREENING, ANALYZE, ALTERED = "fix-screening", "analyze", "altered"
SECTIONS = {
    FIX_POLICY: (
        "Fix the policy",
        "The policy keeps these images out: fix what the reason names, then reopen the image.",
    ),
    REPLACE: (
        "Replace an image already placed",
        (
            "These images are in the registry, and the current playbook refuses them: their "
            "verdict is now `FAILED`. Move to a version that passes. An exception takes the "
            "image off this list, and leaves its verdict as it is."
        ),
    ),
    UPSTREAM: (
        "Wait for a fixed image, or record an exception",
        "The image itself is refused: wait for a fixed upstream image, or record an exception.",
    ),
    FIX_SCREENING: (
        "Fix the screening",
        (
            "Nothing was decided on these images: a tool failed, or the deployment lacks "
            "something. The next screening judges them again once it is fixed."
        ),
    ),
    ANALYZE: (
        "Analyze a placed image again",
        (
            "These images are in the registry. The current playbook could not conclude on the "
            "report uske kept, that report is gone or altered, or a new analysis failed: their "
            "former verdict stays in force. `uske renew` analyzes them again."
        ),
    ),
    ALTERED: (
        "Find who altered a kept report",
        (
            "The report kept for these images is not the one that was written. Nothing was "
            "placed on it. Check who can write to the results. The next screening judges the "
            "images again, and takes them off this list."
        ),
    ),
}
OPERATORS_SECTIONS = (FIX_SCREENING, ANALYZE, ALTERED)
# Reasons whose fix is in the policy file, which its owners write.
POLICY_REASONS = (
    "uske/transformation-refused",
    "uske/remediation-undeclared",
    "uske/unknown-track",
)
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
    operators_repository: str | None = Field(
        default=None,
        description="owner/name for what only the operators can fix; absent, the default",
    )
    inconclusive_after: int = Field(
        default=2,
        ge=1,
        description="screenings in a row an image stays inconclusive before it is listed",
    )
    reports_url: str | None = Field(
        default=None,
        description="URL a report's journal-relative path is appended to; absent, the path",
    )
    label: str = Field(default="uske", min_length=1)

    @field_validator("default_repository", "operators_repository")
    @classmethod
    def _repo(cls, value: str | None) -> str | None:
        if value is not None and not REPO.match(value):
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
        if owner == OPERATORS:
            return self.operators_repository or self.default_repository
        return self.repositories.get(owner, self.default_repository)


def action(data: dict) -> str | None:
    """Which section an event's image belongs in, or None: nobody has anything to do.

    `direct-placement`, `remediation-required` (uske repairs), a reopening (judged again next
    time) and the closures written by hand take an image off every issue. Nobody repairs an
    image already placed (`standing`): refused or to repair, its owners replace it."""
    state, reason = data.get("state"), data.get("reason") or ""
    if data.get("standing"):
        if state in ("rejected", "remediation-required"):
            return REPLACE
        return ANALYZE if state == "inconclusive" else None
    if reason in POLICY_REASONS:
        return FIX_POLICY
    if state == "rejected":
        return UPSTREAM
    # a held image may never come back under that digest: its source's line speaks for it
    if reason == "uske/report-altered" and not data.get("source"):
        return ALTERED
    if state == "inconclusive" and reason != "uske/reopened":
        return FIX_SCREENING
    return None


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
    streak: dict[str, int] = field(
        default_factory=dict
    )  # digest -> inconclusive in a row

    @property
    def operators(self) -> bool:
        return self.owner == OPERATORS

    @classmethod
    def parse(cls, body: str) -> Tracked | None:
        mark, state = MARK.search(body or ""), STATE.search(body or "")
        if not mark:
            return None
        key = json.loads(mark.group(1))
        saved = json.loads(state.group(1)) if state else {}
        return cls(
            key["source"],
            key["owner"],
            saved.get("seen", {}),
            saved.get("images", {}),
            saved.get("streak", {}),
        )

    def _standing(self, digest: str) -> bool:
        """Whether `digest` is listed as an image already placed."""
        return self.images.get(digest, {}).get("action") in (REPLACE, ANALYZE)

    def apply(self, event: dict, config: Config) -> bool:
        """Take one event into account; True when it changed what the issue holds."""
        digest, time = event["subject"], event["time"]
        if self.seen.get(digest, "") >= time:
            return False  # seen already, or older: the image already moved on
        data = event["data"]
        if data.get("signed"):
            return False  # the decision it rests on was an event of its own
        if data.get("removed"):  # purged everywhere: nothing left to replace
            # listed by its source's digest or, once analyzed again, by its own
            gone = {data["removed"]} if data["removed"] != digest else set()
            if not data.get("standing"):
                gone.add(digest)
            listed = {d for d in gone if self._standing(d)}
            for d in listed:
                self.seen[d] = time
                del self.images[d]
            return bool(listed)
        # a placed image analyzed again speaks for itself: its source's entry, written when it
        # still inherited that verdict, is answered
        source = data.get("source") if data.get("standing") else None
        answered = (
            source is not None
            and self._standing(source)
            and (
                data["state"] != "inconclusive"
                or self.images[source]["action"] == ANALYZE
            )
        )
        if answered:
            del self.images[source]
        before = (self.images.get(digest), self.streak.get(digest))
        self.seen[digest] = time
        section = action(data)
        if section == FIX_SCREENING and self.operators:
            self.streak[digest] = self.streak.get(digest, 0) + 1
        else:
            self.streak.pop(digest, None)
        mine = section is not None and (
            (section in OPERATORS_SECTIONS) == self.operators
        )
        if (
            mine
            and self.streak.get(digest, config.inconclusive_after)
            >= config.inconclusive_after
        ):
            keep = ("state", "ref", "reason", "report")
            self.images[digest] = {"time": time, "action": section} | {
                k: data[k] for k in keep if k in data
            }
        else:
            self.images.pop(digest, None)
        # `seen` alone moving changes nothing a reader sees: no write for it
        return answered or before != (self.images.get(digest), self.streak.get(digest))


def title(t: Tracked) -> str:
    n = len(t.images)
    image = "image" if n == 1 else "images"
    policy = policy_of(t.source)
    if t.operators:
        return f"uske: {n} {image} not judged, policy {policy}"
    return f"uske: {n} {image} blocked for {t.owner}, policy {policy}"


def _cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


def _lines(digest: str, img: dict) -> list[str]:
    """The lines to merge to reopen an image, or to record an exception."""
    ref = img.get("ref", "<ref>")
    base = {"ts": "<now, UTC>", "ref": ref, "digest": digest, "ruleset": "none"}
    reopen = base | {"state": "inconclusive", "reason": "uske/reopened"}
    exception = base | {
        "state": "placed-by-exception",
        "arbitration": {"by": "<who decided>", "reason": "<why>"},
    }
    return [
        "",
        (
            "To reopen an image once fixed, or to record an exception, merge one line into "
            f"the file named after the policy file with `.journal.jsonl` ([guide]({GUIDE})). "
            "For the first image:"
        ),
        "",
        "```json",
        *(json.dumps(x, ensure_ascii=False) for x in (reopen, exception)),
        "```",
    ]


def body(t: Tracked, config: Config) -> str:
    policy = policy_of(t.source)
    mark = json.dumps({"source": t.source, "owner": t.owner}, sort_keys=True)
    who = (
        "what nobody could judge" if t.operators else f"what is blocked for `{t.owner}`"
    )
    out = [
        f"<!-- uske:issue {mark} -->",
        f"uske keeps this issue up to date. It lists {who} under policy `{policy}`.",
        "It is closed when none is left.",
    ]
    rows = sorted(t.images.items(), key=lambda kv: (kv[1]["time"], kv[0]))
    shown = 0
    for key, (heading, text) in SECTIONS.items():
        mine = [(d, img) for d, img in rows if img.get("action") == key]
        if not mine:
            continue
        out += ["", f"### {heading}", "", text, ""]
        out += [
            "| Image | Digest | State | Reason | Since | Report |",
            "| --- | --- | --- | --- | --- | --- |",
        ]
        for digest, img in mine[: max(ROWS - shown, 0)]:
            report = img.get("report")
            if report and config.reports_url:
                report = f"[report]({config.reports_url.rstrip('/')}/{report})"
            elif report:
                report = f"`{report}`"
            out.append(
                f"| `{_cell(img.get('ref', '?'))}` | `{digest}` | {img.get('state', '')} | "
                f"{_cell(img.get('reason', ''))} | {img['time']} | {report or ''} |"
            )
        hidden = len(mine) - max(ROWS - shown, 0)
        if hidden > 0:
            out.append(f"\nAnd {hidden} more: `uske decisions --policy-name {policy}`.")
        shown += len(mine)
        if key not in OPERATORS_SECTIONS:
            out += _lines(*mine[0])
    if not rows:
        out += ["", "No image is left."]
    saved = {"seen": t.seen, "images": t.images, "streak": t.streak}
    state = json.dumps(saved, sort_keys=True, separators=(",", ":"))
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
        # Inconclusive streaks on a policy with no operators' issue yet. Lost on a restart: the
        # image is then listed one screening later. A replay recounts them from the journal.
        self.unlisted: dict[tuple[str, str, str], Tracked] = {}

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
            # every event also reaches the operators' issue: what it lists, and what takes off
            for owner in [*(event["data"].get("owners") or [UNOWNED]), OPERATORS]:
                repo = self.config.repository(owner)
                groups.setdefault((repo, event["source"], owner), []).append(event)
        cache: dict[str, dict] = {}
        out = []
        for (repo, source, owner), todo in groups.items():
            if repo not in cache:
                cache[repo] = {**self._issues(repo), **self.known.get(repo, {})}
            issue = cache[repo].get((source, owner))
            if issue:
                tracked = Tracked.parse(issue["body"])
            else:  # a streak counted before any issue: kept while the adapter runs
                tracked = self.unlisted.pop((repo, source, owner), None) or Tracked(
                    source, owner
                )
            changed = False
            for event in todo:
                changed = tracked.apply(event, self.config) or changed
            if not issue and not tracked.images and tracked.streak:
                self.unlisted[(repo, source, owner)] = tracked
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
