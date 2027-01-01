"""The judged reports: kept beside the journal, cited by its lines, handed to knock as evidence."""

from __future__ import annotations

import hashlib
from pathlib import Path, PurePosixPath

from uske import gate, journal, results

# What a line cites, in order: what a person opens first, else the JSON itself.
_CITED = ("md", "html", "json")


def _last_judgment(lines: list[dict], digest: str) -> dict:
    """The last line that decides `digest` itself: neither a record (`placed`, `signed`), which
    judges nothing, nor a closing line (`rebuilt`), which cites the held image's report."""
    found: dict = {}
    for line in lines:
        if (
            line.get("digest") == digest
            and not results.is_record(line)
            and not line.get("rebuilt")
        ):
            found = line
    return found


class NoReport(Exception):
    """No report to rely on: the journal reason that says why."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def _genuine(key: str, body: bytes) -> bool:
    """Whether a kept JSON is the one its name was given for."""
    return hashlib.sha256(body).hexdigest() == PurePosixPath(key).stem


class JudgedReports:
    """One policy's reports in a store, at `reports/<policy>/<digest>/<sha256 of the JSON>.<ext>`.

    The JSON names the judgment: the same one always gets the same name, so a replayed step
    writes nothing, and another one never meets it. The name needs no access to the journal: a
    step without its credentials keeps reports in a local directory, and the step that records
    the lines transfers them, before the lines that cite them.

    The name is also the proof: the JSON is checked against it each time it is read back, and one
    that does not match is never returned.
    """

    def __init__(self, store: journal.DirStore | journal.S3Store, policy: str):
        self.store = store
        self.root = PurePosixPath("reports") / policy

    def _put(self, key: str, body: bytes) -> None:
        if not self.store.report_exists(key):
            self.store.put_report(key, body)
        elif (
            key.endswith(".json")
            and _genuine(key, body)
            and not _genuine(key, self.store.get_report(key))
        ):
            # altered since: left there, the same judgment made again could never be read
            self.store.put_report(key, body, replace=True)

    def keep(self, digest: str, report: Path) -> str | None:
        """Keep the regis JSON `report` and its readable forms, beside it under the same name.

        The citation: the Markdown, else the HTML, else the JSON, as a path relative to the
        store. None when regis wrote no JSON: nothing was judged.
        """
        if not report.is_file():
            return None
        name = hashlib.sha256(report.read_bytes()).hexdigest()
        forms = [ext for ext in _CITED if report.with_suffix(f".{ext}").is_file()]
        for ext in forms:
            self._put(
                str(self.root / digest / f"{name}.{ext}"),
                report.with_suffix(f".{ext}").read_bytes(),
            )
        return str(self.root / digest / f"{name}.{forms[0]}")

    def transfer(self, kept: Path) -> None:
        """Copy here the policy's reports another step kept in the directory `kept`."""
        source = journal.DirStore(kept)
        for key in source.report_keys():
            if PurePosixPath(key).is_relative_to(self.root):
                self._put(key, source.get_report(key))

    def evidence(self, lines: list[dict], digest: str) -> bytes:
        """The JSON the last judgment of `digest` rests on, never the report of an earlier one.
        NoReport when it cites none, or as `read` says."""
        return self.read(_last_judgment(lines, digest).get("report"))

    def read(self, cited: str | None) -> bytes:
        """The JSON of the report a line cites. NoReport when it cites none, when the report is
        gone, or when its content is not the one it was named after."""
        if not cited:
            raise NoReport(gate.REPORT_MISSING)
        key = str(PurePosixPath(cited).with_suffix(".json"))
        if not self.store.report_exists(key):
            raise NoReport(gate.REPORT_MISSING)
        body = self.store.get_report(key)
        if not _genuine(key, body):
            raise NoReport(gate.REPORT_ALTERED)
        return body
