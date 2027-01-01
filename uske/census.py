"""Count the bypass instead of estimating it (objective 2, KR2).

Three steps, in this order, because the order is what makes it cheap:

1. **Enumerate** the fleet through Harbor's API. Digests come back from the registry's own
   index; no image is pulled, which is what separates this from `knock audit` on the whole
   fleet (46-115 h, specification gap 22).
2. **Subtract** what came through the door: knock's stamp (`io.knock.policy`, the same
   predicate knock's own coverage uses), then the repositories the existing chain owns
   (D-26, IF-08). What is left is suspect. The stamp says knock placed the image, not that
   `uske` let it in: a direct `knock reconcile` stamps too. So the stamped images are compared
   with the placements the journals record, and those the journal does not know are counted
   apart, as `unrecorded`: an unstamped image and a stamped one do not call for the same action.
3. **Ask the usage oracle** about the suspects *only*. The oracle is the command the house
   already runs for its retention (`KNOCK_USAGE_ORACLE_CMD`, specification 7.3): JSON in,
   `{"last_seen": <ISO|null>}` out. Filtering before asking keeps the call volume on the
   suspect set rather than the whole fleet.

The numerator is the bypass **in service**, not the bypass *stored*: an image nobody runs
costs nobody anything.

**A journal that cannot answer accuses nobody.** A stamped image placed before its policy's
journal began, or whose journal is absent or unreadable, is `undetermined`: reported, with the
reason, and never counted as a bypass.

**The oracle fails the other way round here.** For `knock purge`, no answer means "protect"
— silence is treated as use. A census must not do that: silence treated as "not in service"
would quietly shrink the number this exists to report. Unanswered suspects are counted
apart, as `unknown`, and the report carries them as the bound on its own result.
"""

from __future__ import annotations

import base64
import json
import shlex
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Annotated

from pydantic import BaseModel, BeforeValidator, ConfigDict, ValidationError

# knock's definitive provenance signal, read exactly as knock's own coverage predicate reads it
# (knock/domain/coverage.py, `is_stamped`): the namespaced lineage key under the default prefix.
STAMP_KEY = "io.knock.policy"
# The rest of the stamp, as knock writes it (knock/domain/stamp.py).
IMPORT_KEY = "io.knock.import"
VARIANT_KEY = "io.knock.variant"
SOURCE_KEY = "org.opencontainers.image.base.digest"  # the source an image was made from
CREATED_KEY = "org.opencontainers.image.created"  # when knock placed it
EXCEPTION = "placed-by-exception"  # the state a person writes by hand
PAGE_SIZE = 100
HOUSE_IDLE_DAYS = 15  # the window the existing retention uses (specification 7.3)


class CensusError(Exception):
    """A technical failure: Harbor or the oracle unusable, or an unreadable answer."""


# --- enumerate ------------------------------------------------------------------------------


class Harbor:
    """Harbor's v2.0 API, read-only and paginated. No image is ever pulled.

    Two behaviours of a real Harbor (v2.14, checked on 2026-12-19) shape this class:

    - **Credentials go on the first request.** Harbor answers an anonymous `GET /projects` with
      200 and the public projects alone, never with a 401 challenge, so a client that waits for
      one (urllib's `HTTPBasicAuthHandler`) never authenticates and the private projects drop
      out of the count without a word.
    - **A repository name is escaped twice.** `team/app` travels as `team%252Fapp`; escaped
      once, Harbor answers 404.
    """

    def __init__(self, url: str, user: str, password: str):
        self.api = url.rstrip("/") + "/api/v2.0"
        token = base64.b64encode(f"{user}:{password}".encode()).decode("ascii")
        self._headers = {
            "Accept": "application/json",
            "Authorization": f"Basic {token}",
        }
        self._opener = urllib.request.build_opener()

    def _get(self, path: str, query: dict | None = None) -> bytes:
        url = f"{self.api}{path}"
        if query:
            url += f"?{urllib.parse.urlencode(query)}"
        request = urllib.request.Request(url, headers=self._headers)
        try:
            with self._opener.open(request, timeout=60) as response:
                return response.read()
        except urllib.error.HTTPError as exc:
            raise CensusError(f"Harbor GET {path}: HTTP {exc.code}") from exc
        except (urllib.error.URLError, TimeoutError) as exc:
            raise CensusError(f"Harbor GET {path}: {exc}") from exc

    def authenticate(self) -> None:
        """Refuse to count with credentials Harbor does not accept.

        Wrong credentials are not refused by the listings: Harbor serves them as anonymous, so
        the census would come out whole-looking with the public projects alone. This endpoint
        answers 401 instead, and answers a robot account too (`/users/current` gives a robot
        412).
        """
        try:
            self._get("/users/current/permissions")
        except CensusError as exc:
            raise CensusError(
                f"{exc}: Harbor refused these credentials, and would have served the "
                "listings as anonymous, public projects only"
            ) from exc

    def _pages(self, path: str, query: dict | None = None) -> list:
        out, page = [], 1
        while True:
            raw = self._get(
                path, {**(query or {}), "page": page, "page_size": PAGE_SIZE}
            )
            batch = json.loads(raw) if raw else []
            out += batch
            if len(batch) < PAGE_SIZE:
                return out
            page += 1

    def projects(self) -> list[str]:
        return [p["name"] for p in self._pages("/projects")]

    def repositories(self, project: str) -> list[str]:
        # Harbor returns "project/repo"; the artifact path wants the repo part alone, escaped.
        return [
            r["name"].split("/", 1)[1]
            for r in self._pages(
                f"/projects/{urllib.parse.quote(project, safe='')}/repositories"
            )
            if "/" in r["name"]
        ]

    def artifacts(self, project: str, repository: str) -> list[dict]:
        path = (
            f"/projects/{urllib.parse.quote(project, safe='')}"
            f"/repositories/{_twice(repository)}/artifacts"
        )
        return self._pages(path, {"q": "type=IMAGE", "with_tag": "true"})


def _twice(repository: str) -> str:
    """`team/app` as Harbor wants it in a path: `team%252Fapp`."""
    return urllib.parse.quote(urllib.parse.quote(repository, safe=""), safe="")


def walk(
    harbor, projects: list[str] | None = None, skip: list[str] | None = None
) -> list[dict]:
    """Every image artifact in the fleet, as `{project, repository, digest, tags, annotations}`.

    `skip` names projects that hold no fleet: knock's transit, where a rebuild waits until it
    is promoted, would otherwise count every held rebuild as a bypass.

    An artifact with no digest is dropped: Harbor has nothing we can key on, and inventing a
    key would put a phantom in the count.
    """
    harbor.authenticate()
    fleet = []
    for project in projects or harbor.projects():
        if project in (skip or ()):
            continue
        for repository in harbor.repositories(project):
            for artifact in harbor.artifacts(project, repository):
                digest = artifact.get("digest")
                if not digest:
                    continue
                fleet.append(
                    {
                        "project": project,
                        "repository": f"{project}/{repository}",
                        "digest": digest,
                        "tags": [t.get("name") for t in artifact.get("tags") or []],
                        "annotations": artifact.get("annotations") or {},
                    }
                )
    return fleet


# --- subtract -------------------------------------------------------------------------------


def suspects(
    fleet: list[dict], known_repositories: set[str] | None = None
) -> list[dict]:
    """The fleet minus what came through a door: stamped by knock, or owned by the existing
    chain (D-26 — an image the existing chain admitted has bypassed nothing).

    `known_repositories` are `project/repo` names, the list IF-08 owes us and that gap 14
    says nobody produces yet. Absent, everything unstamped is suspect, which over-counts by
    exactly the size of the existing chain — stated in the report, never silently.
    """
    known = known_repositories or set()
    return [
        a
        for a in fleet
        if STAMP_KEY not in a["annotations"] and a["repository"] not in known
    ]


# --- compare with the journal ---------------------------------------------------------------

# A policy's journal, as flat lines in the order written; CensusError when it cannot be read.
ReadJournal = Callable[[str], list[dict]]


def unrecorded(
    fleet: list[dict], read: ReadJournal
) -> tuple[list[dict], list[tuple[dict, str]]]:
    """The stamped images split from the journals: (never placed by `uske`, undetermined and why).

    The stamp names the policy, so each image is looked up in that policy's journal. It went
    through `uske` when a placement line records its digest (a screening's, a promotion's), or
    when a person recorded an exception on it or on the source it was made from.

    The repositories of the existing chain are not subtracted here: knock's stamp already says
    that chain is not what placed the image.
    """
    policies: dict[str, list[dict]] = {}
    for artifact in fleet:
        if STAMP_KEY in artifact["annotations"]:
            policies.setdefault(artifact["annotations"][STAMP_KEY], []).append(artifact)
    missing: list[dict] = []
    undetermined: list[tuple[dict, str]] = []
    for policy, stamped in policies.items():
        try:
            lines = read(policy)
        except CensusError as exc:
            undetermined += [(a, str(exc)) for a in stamped]
            continue
        if not lines:
            undetermined += [(a, f"the journal of {policy} is empty") for a in stamped]
            continue
        placed = {line["placed"] for line in lines if line.get("placed")}
        excepted = {line["digest"] for line in lines if line["state"] == EXCEPTION}
        began = min(line["ts"] for line in lines)
        for artifact in stamped:
            digest = artifact["digest"]
            source = artifact["annotations"].get(SOURCE_KEY)
            if digest in placed or digest in excepted or source in excepted:
                continue
            created = _created(artifact)
            if created is None:
                undetermined.append((artifact, "the stamp carries no readable date"))
            elif created < datetime.fromisoformat(began):
                undetermined.append(
                    (artifact, f"placed before the journal of {policy} began, {began}")
                )
            else:
                missing.append(artifact)
    return missing, undetermined


def _created(artifact: dict) -> datetime | None:
    try:
        created = datetime.fromisoformat(artifact["annotations"].get(CREATED_KEY) or "")
    except ValueError:
        return None
    return created if created.tzinfo else None


# --- ask ------------------------------------------------------------------------------------

Ask = Callable[[dict], dict]


def command_oracle(command: str, timeout: int = 30) -> Ask:
    """The usage oracle as `knock` speaks it: the JSON query on stdin, `{"last_seen": ...}` on
    stdout, exit 0 to answer. The very command the house retention already runs."""
    argv = shlex.split(command)
    if not argv:
        raise CensusError("empty oracle command")

    def ask(query: dict) -> dict:
        try:
            done = subprocess.run(
                argv,
                input=json.dumps(query),
                capture_output=True,
                text=True,
                timeout=timeout,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise CensusError(str(exc)) from exc
        if done.returncode != 0:
            raise CensusError(f"oracle failed: {done.stderr.strip()}")
        try:
            answer = json.loads(done.stdout)
        except json.JSONDecodeError as exc:
            raise CensusError(f"oracle: invalid JSON: {exc}") from exc
        return answer

    return ask


def in_service(
    suspect: list[dict],
    ask: Ask,
    *,
    idle_days: int = HOUSE_IDLE_DAYS,
    now: datetime | None = None,
) -> tuple[list[dict], list[dict], list[dict]]:
    """Split the suspects into (seen, unseen, unknown) by asking the oracle one digest at a time.

    An oracle that errors, times out or answers unreadably puts its digest in `unknown` — never
    in `unseen`. That is the inverse of `knock purge`'s fail-closed, and deliberate: there,
    silence must protect an image; here, silence must not shrink a count.
    """
    now = now or datetime.now(UTC)
    since = now - timedelta(days=idle_days)
    seen, unseen, unknown = [], [], []
    for artifact in suspect:
        query = {
            "digest": artifact["digest"],
            "image_ref": f"{artifact['repository']}:{(artifact['tags'] or ['<untagged>'])[0]}",
            "identity": {  # the stamp's, as knock's purge sends it; null when unstamped
                "policy": artifact["annotations"].get(STAMP_KEY),
                "import": artifact["annotations"].get(IMPORT_KEY),
                "variant": artifact["annotations"].get(VARIANT_KEY),
            },
            "since": since.isoformat(),
        }
        try:
            answer = OracleAnswer.model_validate(ask(query))
        except ValidationError as exc:
            error = exc.errors()[0]
            where = ".".join(str(p) for p in error["loc"])
            reason = f"oracle: {where + ': ' if where else ''}{error['msg']}"
            unknown.append({**artifact, "reason": reason})
            continue
        except CensusError as exc:
            unknown.append({**artifact, "reason": str(exc)})
            continue
        last_seen = answer.last_seen
        if last_seen is None:
            unseen.append(artifact)
        else:
            seen.append(
                {
                    **artifact,
                    "last_seen": last_seen.isoformat(),
                    "detail": answer.detail,
                }
            )
    return seen, unseen, unknown


def _timestamp(value: object) -> datetime:
    """A malformed value raises rather than pass for `null`: a bad string must not read as
    "nobody runs this"."""
    if not isinstance(value, str) or not value:
        raise ValueError(f"invalid last_seen {value!r}")
    return datetime.fromisoformat(value)


class OracleAnswer(BaseModel):
    """What the usage oracle prints, as knock's purge reads it (ADR-0005). `null` or absent
    `last_seen` means genuinely unseen."""

    model_config = ConfigDict(strict=True, extra="allow")
    last_seen: Annotated[datetime, BeforeValidator(_timestamp)] | None = None
    detail: str = ""


# --- the count ------------------------------------------------------------------------------


def report(
    fleet: list[dict],
    suspect: list[dict],
    split=None,
    *,
    idle_days: int = HOUSE_IDLE_DAYS,
    known_repositories: set[str] | None = None,
    compared: tuple[list[dict], list[tuple[dict, str]]] | None = None,
    unrecorded_split=None,
) -> dict:
    """The census: a count, and everything that bounds it.

    `split` is `in_service`'s triple, or None when no oracle was given — then only the stored
    bypass is reported, and the in-service question stays open rather than being answered by
    default.

    `compared` is `unrecorded`'s pair, or None when no journal was given, and `unrecorded_split`
    the oracle's answer on its first half. They fill `unrecorded` and `undetermined`, never the
    `bypass_*` figures, which count the unstamped images.
    """
    stamped = (
        len(fleet) - len(suspect) - _unstamped_but_known(fleet, known_repositories)
    )
    caveats = []
    if not known_repositories:
        caveats.append(
            "no existing-chain repository list (IF-08, gap 14): the suspect set "
            "still holds everything that chain admitted, so the bypass is an "
            "upper bound, not the number"
        )
    if fleet and stamped == 0:
        caveats.append(
            "not one artifact in the fleet carries the knock stamp: either nothing "
            "has been placed yet, or Harbor is not returning manifest annotations — "
            "check before reading the rate"
        )
    out = {
        "fleet": len(fleet),
        "suspect": len(suspect),
        "idle_days": idle_days,
        "caveats": caveats,
        **_compared(compared, unrecorded_split, caveats),
    }
    if split is None:
        out["bypass_stored"] = len(suspect)
        out["bypass_in_service"] = None  # not asked, so not answered
        return out
    seen, unseen, unknown = split
    out["bypass_stored"] = len(suspect)
    out["bypass_in_service"] = len(seen)
    out["not_in_service"] = len(unseen)
    out["unknown"] = len(unknown)
    answered = len(seen) + len(unseen)
    out["rate_in_service"] = round(len(seen) / len(fleet), 4) if fleet else None
    out["bound"] = {"low": len(seen), "high": len(seen) + len(unknown)}
    if unknown:
        caveats.append(
            f"{len(unknown)} of {len(suspect)} suspects went unanswered by the "
            f"oracle: the count is between {len(seen)} and {len(seen) + len(unknown)}"
        )
    if suspect and answered == 0:
        caveats.append(
            "the oracle answered nothing at all: the census has no in-service "
            "figure, only the stored bypass"
        )
    return out


def _compared(compared, split, caveats: list[str]) -> dict:
    """The stamped images' two figures; what bounds them goes to `caveats`."""
    if compared is None:
        caveats.append(
            "no journal given (--results): an image knock placed without uske carries the "
            "stamp, and is not counted"
        )
        return {"unrecorded": None, "undetermined": None}
    missing, undetermined = compared
    for reason, count in Counter(reason for _, reason in undetermined).items():
        caveats.append(
            f"{count} stamped images undetermined, not counted as a bypass: {reason}"
        )
    counts: dict = {"stored": len(missing), "in_service": None}
    if split is not None:
        seen, unseen, unknown = split
        counts |= {
            "in_service": len(seen),
            "not_in_service": len(unseen),
            "unknown": len(unknown),
            "bound": {"low": len(seen), "high": len(seen) + len(unknown)},
        }
        if unknown:
            caveats.append(
                f"{len(unknown)} of {len(missing)} unrecorded images went unanswered by "
                f"the oracle: the count is between {len(seen)} and "
                f"{len(seen) + len(unknown)}"
            )
    return {"unrecorded": counts, "undetermined": len(undetermined)}


def _unstamped_but_known(fleet: list[dict], known_repositories: set[str] | None) -> int:
    known = known_repositories or set()
    return sum(
        1
        for a in fleet
        if STAMP_KEY not in a["annotations"] and a["repository"] in known
    )
