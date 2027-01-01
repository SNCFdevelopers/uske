"""The judged reports, through their interface, on both stores."""

from __future__ import annotations

import hashlib
import tempfile
import unittest
from pathlib import Path

from tests.fakes.s3 import FakeS3
from uske import journal, reports

D1, D2 = ("sha256:" + c * 64 for c in "12")


class Cases:
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.store = self.open()
        self.judged = reports.JudgedReports(self.store, "p")

    def regis(self, where: str, **forms: str) -> Path:
        """What regis wrote: `report.<ext>` per form."""
        out = self.tmp / where
        out.mkdir()
        for ext, text in forms.items():
            (out / f"report.{ext}").write_text(text)
        return out / "report.json"

    def key(self, body: str, ext: str) -> str:
        return f"reports/p/{D1}/{hashlib.sha256(body.encode()).hexdigest()}.{ext}"

    def test_the_line_cites_what_a_person_opens_first(self):
        for n, (forms, ext) in enumerate(
            [
                ({"json": "1", "html": "h", "md": "m"}, "md"),
                ({"json": "2", "html": "h"}, "html"),
                ({"json": "3"}, "json"),
            ]
        ):
            with self.subTest(ext):
                cited = self.judged.keep(D1, self.regis(f"r{n}", **forms))
                self.assertEqual(cited, self.key(forms["json"], ext))
                for form, text in forms.items():
                    got = self.store.get_report(self.key(forms["json"], form))
                    self.assertEqual(got, text.encode())

    def test_without_the_json_nothing_is_kept(self):
        self.assertIsNone(self.judged.keep(D1, self.regis("r", md="m")))
        self.assertEqual(self.store.report_keys(), [])

    def test_the_same_judgment_is_kept_once_another_never_meets_it(self):
        first = self.regis("r1", json="1", html="h")
        cited = self.judged.keep(D1, first)
        self.assertEqual(self.judged.keep(D1, first), cited)
        self.assertEqual(len(self.store.report_keys()), 2)
        self.assertNotEqual(self.judged.keep(D1, self.regis("r2", json="2")), cited)
        self.assertEqual(self.store.get_report(self.key("1", "json")), b"1")

    def test_a_report_kept_aside_is_found_where_its_line_cites_it(self):
        aside = journal.DirStore(self.tmp / "kept")
        cited = reports.JudgedReports(aside, "p").keep(D1, self.regis("r", json="1"))
        reports.JudgedReports(aside, "other").keep(D1, self.tmp / "r/report.json")
        (self.tmp / "secret").write_text("x")
        (aside.root / "reports/p/link.json").symlink_to(self.tmp / "secret")
        for _ in range(2):  # a retried step writes nothing more, and fails nothing
            self.judged.transfer(aside.root)
            self.assertEqual(self.store.report_keys(), [cited])
        line = {"digest": D1, "state": "direct-placement", "report": cited}
        self.assertEqual(self.judged.evidence([line], D1), b"1")

    def alter(self, cited: str) -> None:
        key = str(Path(cited).with_suffix(".json"))
        self.store.put_report(key, b"forged", replace=True)

    def test_an_altered_report_is_never_returned(self):
        cited = self.judged.keep(D1, self.regis("r", json="1", md="m"))
        self.alter(cited)
        line = {"digest": D1, "state": "direct-placement", "report": cited}
        for read in (
            lambda: self.judged.read(cited),
            lambda: self.judged.evidence([line], D1),
        ):
            with self.assertRaises(reports.NoReport) as caught:
                read()
            self.assertEqual(caught.exception.reason, "uske/report-altered")

    def test_the_same_judgment_made_again_replaces_the_altered_report(self):
        regis = self.regis("r", json="1")
        cited = self.judged.keep(D1, regis)
        self.alter(cited)
        self.judged.keep(D1, regis)
        self.assertEqual(self.judged.read(cited), b"1")
        aside = journal.DirStore(self.tmp / "kept")
        reports.JudgedReports(aside, "p").keep(D1, regis)
        self.alter(cited)
        self.judged.transfer(aside.root)
        self.assertEqual(self.judged.read(cited), b"1")
        self.assertEqual(self.store.report_keys(), [cited])
        # never the other way round
        aside.put_report(cited, b"forged", replace=True)
        self.judged.transfer(aside.root)
        self.assertEqual(self.judged.read(cited), b"1")

    def test_nothing_was_kept_aside(self):
        self.judged.transfer(self.tmp / "absent")
        self.assertEqual(self.store.report_keys(), [])

    def test_the_evidence_is_the_last_judgment_of_the_digest_itself(self):
        own = self.judged.keep(D1, self.regis("r1", json="own", md="m"))
        held = self.judged.keep(D2, self.regis("r2", json="held"))
        judged = {"digest": D1, "state": "direct-placement", "report": own}
        unjudged = {"digest": D1, "state": "direct-placement"}
        cases = {
            "cited by its Markdown": ([judged], b"own"),
            "a placement judges nothing": (
                [judged, {**unjudged, "placed": D2}],
                b"own",
            ),
            "a closing line cites the held image's": (
                [judged, {**judged, "report": held, "rebuilt": D2}],
                b"own",
            ),
            "never an earlier judgment's": ([judged, unjudged], None),
            "never decided": ([{**judged, "digest": D2}], None),
            "the report is gone": ([{**judged, "report": "reports/p/x.md"}], None),
        }
        for name, (lines, expected) in cases.items():
            with self.subTest(name):
                if expected is not None:
                    self.assertEqual(self.judged.evidence(lines, D1), expected)
                    continue
                with self.assertRaises(reports.NoReport) as caught:
                    self.judged.evidence(lines, D1)
                self.assertEqual(caught.exception.reason, "uske/report-missing")


class InADirectory(Cases, unittest.TestCase):
    def open(self):
        return journal.DirStore(self.tmp / "results")


class UnderAnS3Prefix(Cases, unittest.TestCase):
    def open(self):
        return journal.S3Store("s3://uske/results", client=FakeS3())


if __name__ == "__main__":
    unittest.main()
