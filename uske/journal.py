"""Where a policy's journal lives: a directory, or immutable segments under an S3 prefix (design D1, D2)."""

from __future__ import annotations

import fcntl
import json
import re
import secrets
from datetime import UTC, datetime
from pathlib import Path

from botocore.exceptions import BotoCoreError, ClientError, NoCredentialsError

from uske import events, results


class JournalError(Exception):
    """The journal cannot be read or written: the step stops before any placement."""


_NO_CREDENTIALS = "set AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY and AWS_ENDPOINT_URL for an s3:// --results"


def _fail(where: str, exc: Exception) -> JournalError:
    if isinstance(exc, NoCredentialsError):
        return JournalError(_NO_CREDENTIALS)
    return JournalError(f"{where}: {exc}")


# Next to the journals: where `notify` keeps, per policy and sink, the id of the last event a sink
# accepted. Never a policy's name under an S3 prefix.
CURSORS = "cursors"
RESERVED = ("reports", CURSORS)


def _cursor(body: bytes, where: str) -> str | None:
    try:
        value = json.loads(body)
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise JournalError(f"{where}: not a delivery cursor: {exc}") from exc
    if not isinstance(value, dict) or not isinstance(value.get("id"), str):
        raise JournalError(f"{where}: not a delivery cursor")
    return value["id"]


def _parse(raw: list[tuple[str, int, str]]) -> list[dict]:
    out = []
    for where, n, text in raw:
        try:
            out.append(events.unwrap(json.loads(text)))
        except json.JSONDecodeError as exc:
            raise JournalError(f"{where}:{n}: {exc.msg}") from exc
        except events.EventError as exc:
            raise JournalError(f"{where}:{n}: {exc}") from exc
    return out


class DirStore:
    def __init__(self, root: str | Path):
        self.root = Path(root)

    def names(self) -> list[str]:
        return sorted(p.stem for p in self.root.glob("*.jsonl") if p.is_file())

    def raw(self, policy: str) -> list[tuple[str, int, str]]:
        path = results.path_for(self.root, policy)
        if not path.exists():
            return []
        text = path.read_text("utf-8").split("\n")
        return [
            (path.name, n, t.removesuffix("\r"))
            for n, t in enumerate(text, 1)
            if t.strip()
        ]

    def read(self, policy: str) -> list[dict]:
        return _parse(self.raw(policy))

    def append(
        self,
        policy: str,
        lines: list[dict],
        rule=results.keep,
        *,
        envelope: events.Envelope | None,
    ) -> tuple[int, list[str]]:
        path = results.path_for(self.root, policy)
        self.read(policy)  # an unreadable line stops here, as a JournalError
        path.parent.mkdir(parents=True, exist_ok=True)
        # the lock file is never named *.jsonl: names() and the decisions read those
        with path.with_name(path.name + ".lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            return results.append(path, lines, rule, envelope=envelope)

    def get_cursor(self, policy: str, sink: str) -> str | None:
        path = self.root / CURSORS / policy / f"{sink}.json"
        if not path.exists():
            return None
        try:
            return _cursor(path.read_bytes(), str(path))
        except OSError as exc:
            raise JournalError(f"{path}: {exc}") from exc

    def put_cursor(self, policy: str, sink: str, event_id: str) -> None:
        path = self.root / CURSORS / policy / f"{sink}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"id": event_id}) + "\n")

    def report_exists(self, relative: str) -> bool:
        return (self.root / relative).exists()

    def report_keys(self) -> list[str]:
        base = self.root / "reports"
        return sorted(
            str(f.relative_to(self.root))
            for f in base.rglob("*")
            if f.is_file() and not f.is_symlink()
        )

    def get_report(self, relative: str) -> bytes:
        return (self.root / relative).read_bytes()

    def put_report(self, relative: str, body: bytes, replace: bool = False) -> None:
        target = self.root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        if replace:
            fresh = target.with_name(f"{target.name}.{secrets.token_hex(4)}.tmp")
            fresh.write_bytes(body)
            fresh.replace(target)  # never half a report
            return
        with target.open("xb") as dst:
            dst.write(body)


class S3Store:
    def __init__(self, url: str, client=None):
        bucket, _, prefix = url.removeprefix("s3://").partition("/")
        self.bucket, self.prefix = bucket, prefix.strip("/")
        if client is None:
            import boto3  # ponytail: the client is built lazily, so a directory screening never opens one
            from botocore.config import Config

            try:
                client = boto3.client(
                    "s3", config=Config(s3={"addressing_style": "path"})
                )
            except ValueError as exc:  # e.g. an invalid AWS_ENDPOINT_URL
                raise JournalError(f"s3://{self.bucket}: {exc}") from exc
        self.s3 = client
        self._versioned = False

    def _guard(self, policy: str) -> None:
        if policy in RESERVED:
            raise JournalError(f"{policy} is reserved under an S3 prefix")

    def _key(self, *parts: str) -> str:
        return "/".join(p for p in (self.prefix, *parts) if p)

    def _list(self, prefix: str, delimiter: str | None = None) -> list[dict]:
        out: list[dict] = []
        try:
            pages = self.s3.get_paginator("list_objects_v2").paginate(
                Bucket=self.bucket,
                Prefix=prefix,
                **({"Delimiter": delimiter} if delimiter else {}),
            )
            for page in pages:
                out += page.get("Contents", []) + page.get("CommonPrefixes", [])
        except (BotoCoreError, ClientError) as exc:
            raise _fail(f"s3://{self.bucket}/{prefix}", exc) from exc
        return out

    def names(self) -> list[str]:
        found = self._list(self._key("") + ("/" if self.prefix else ""), delimiter="/")
        names = [
            o["Prefix"].rstrip("/").rsplit("/", 1)[-1] for o in found if "Prefix" in o
        ]
        return sorted(n for n in names if n not in RESERVED)

    def raw(self, policy: str) -> list[tuple[str, int, str]]:
        self._guard(policy)
        out = []
        for obj in sorted(self._list(self._key(policy) + "/"), key=lambda o: o["Key"]):
            try:
                got = self.s3.get_object(Bucket=self.bucket, Key=obj["Key"])
                body = got["Body"].read().decode("utf-8")
            except (BotoCoreError, ClientError, UnicodeDecodeError) as exc:
                raise _fail(f"s3://{self.bucket}/{obj['Key']}", exc) from exc
            name = obj["Key"].rsplit("/", 1)[-1]
            out += [
                (name, n, t.removesuffix("\r"))
                for n, t in enumerate(body.split("\n"), 1)
                if t.strip()
            ]
        return out

    def read(self, policy: str) -> list[dict]:
        return _parse(self.raw(policy))

    def _check_versioning(self) -> None:
        if self._versioned:
            return
        try:
            status = self.s3.get_bucket_versioning(Bucket=self.bucket).get("Status")
        except (BotoCoreError, ClientError) as exc:  # never write blind
            raise _fail(
                f"{self.bucket}: cannot read the bucket's versioning", exc
            ) from exc
        if status != "Enabled":
            raise JournalError(
                f"{self.bucket}: versioning is {status or 'off'}, the journal needs it Enabled"
            )
        self._versioned = True

    def _put(self, key: str, body: bytes, replace: bool = False) -> None:
        create_only = {} if replace else {"IfNoneMatch": "*"}
        try:
            self.s3.put_object(Bucket=self.bucket, Key=key, Body=body, **create_only)
        except (BotoCoreError, ClientError) as exc:
            raise _fail(f"s3://{self.bucket}/{key}", exc) from exc

    def append(
        self,
        policy: str,
        lines: list[dict],
        rule=results.keep,
        *,
        envelope: events.Envelope | None,
    ) -> tuple[int, list[str]]:
        kept, stale = rule(self.read(policy), lines)
        if not kept:
            return 0, stale
        self._check_versioning()
        first = (
            kept[0] if envelope else kept[0].get("data") or {}
        )  # a migration: events
        run = re.sub(r"[^a-z0-9.-]", "-", (first.get("run") or "none").lower())[:63]
        # ponytail: segments order by each pod's wall clock; steps are seconds apart and keep() guards by ts. A shared sequence would be the upgrade.
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
        key = self._key(policy, f"{stamp}-{run}-{secrets.token_hex(4)}.jsonl")
        self._put(key, results.encode(kept, envelope).encode())
        return len(kept), stale

    def get_cursor(self, policy: str, sink: str) -> str | None:
        key = self._key(CURSORS, policy, f"{sink}.json")
        try:
            body = self.s3.get_object(Bucket=self.bucket, Key=key)["Body"].read()
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") in ("404", "NoSuchKey"):
                return None
            raise _fail(f"s3://{self.bucket}/{key}", exc) from exc
        except BotoCoreError as exc:
            raise _fail(f"s3://{self.bucket}/{key}", exc) from exc
        return _cursor(body, f"s3://{self.bucket}/{key}")

    def put_cursor(self, policy: str, sink: str, event_id: str) -> None:
        # the one object uske overwrites: a cursor moves, the bucket's versions keep its history
        key = self._key(CURSORS, policy, f"{sink}.json")
        try:
            self.s3.put_object(
                Bucket=self.bucket, Key=key, Body=json.dumps({"id": event_id}).encode()
            )
        except (BotoCoreError, ClientError) as exc:
            raise _fail(f"s3://{self.bucket}/{key}", exc) from exc

    def report_exists(self, relative: str) -> bool:
        key = self._key(relative)
        try:
            self.s3.head_object(Bucket=self.bucket, Key=key)
            return True
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") in (
                "404",
                "NoSuchKey",
                "NotFound",
            ):
                return False
            raise _fail(f"s3://{self.bucket}/{key}", exc) from exc
        except BotoCoreError as exc:
            raise _fail(f"s3://{self.bucket}/{key}", exc) from exc

    def report_keys(self) -> list[str]:
        cut = len(self._key("")) + (1 if self.prefix else 0)
        found = self._list(self._key("reports") + "/")
        return sorted(o["Key"][cut:] for o in found if not o["Key"].endswith("/"))

    def get_report(self, relative: str) -> bytes:
        key = self._key(relative)
        try:
            return self.s3.get_object(Bucket=self.bucket, Key=key)["Body"].read()
        except (BotoCoreError, ClientError) as exc:
            raise _fail(f"s3://{self.bucket}/{key}", exc) from exc

    def put_report(self, relative: str, body: bytes, replace: bool = False) -> None:
        self._check_versioning()  # what is replaced stays readable as an older version
        self._put(self._key(relative), body, replace)


def open_store(results_arg: str | Path) -> DirStore | S3Store:
    text = str(results_arg)
    return S3Store(text) if text.startswith("s3://") else DirStore(text)
