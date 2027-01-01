"""The judged reports: kept beside the journal, cited by its lines, handed to knock as evidence."""

from __future__ import annotations

import hashlib
from pathlib import Path, PurePosixPath

from uske import journal, results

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


class JudgedReports:
    """One policy's reports in a store, at `reports/<policy>/<digest>/<sha256 of the JSON>.<ext>`.

    The JSON names the judgment: the same one always gets the same name, so a replayed step
    writes nothing, and another one never meets it. The name needs no access to the journal: a
    step without its credentials keeps reports in a local directory, and the step that records
    the lines transfers them, before the lines that cite them.
    """

    def __init__(self, store: journal.DirStore | journal.S3Store, policy: str):
        self.store = store
        self.root = PurePosixPath("reports") / policy

    def _put(self, key: str, body: bytes) -> None:
        if not self.store.report_exists(key):
            self.store.put_report(key, body)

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

    def evidence(self, lines: list[dict], digest: str) -> bytes | None:
        """The JSON the last judgment of `digest` rests on, or None when it cites none or it is
        gone: never the report of an earlier judgment."""
        cited = _last_judgment(lines, digest).get("report")
        return self.read(cited) if cited else None

    def read(self, cited: str) -> bytes | None:
        """The JSON of the report a line cites, or None when it is gone."""
        key = str(PurePosixPath(cited).with_suffix(".json"))
        return self.store.get_report(key) if self.store.report_exists(key) else None
