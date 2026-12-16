"""A journal line written under `transformation-required` reads as `remediation-required`, and
the file is never rewritten (classe-reparable)."""

import contextlib
import io
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from uske import cli, decisions, gate, results

S = "sha256:" + "a" * 64
H = "sha256:" + "b" * 64
OP = {"sourceDigest": S, "source": "hub/app", "sourceTag": "1"}


def source(state: str) -> dict:
    return {
        "ts": "2026-10-01T00:00:00Z",
        "ref": "hub/app:1",
        "digest": S,
        "state": state,
        "ruleset": "r",
        "repairable": True,
    }


CLOSING = {
    "ts": "2026-10-02T00:00:00Z",
    "ref": "hub/app:1",
    "digest": S,
    "state": "quarantine",
    "ruleset": "r",
    "rebuilt": H,
    "reason": "uske/remediation-refused",
}


class LegacyState(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)

    def journal(self, *lines: dict) -> Path:
        path = self.dir / "p.jsonl"
        path.write_text("".join(json.dumps(l) + "\n" for l in lines))
        return path

    def decide(self, path: Path) -> str | None:
        lines = results.read(path)
        return gate._decide(OP, results.last_verdicts(lines), lines, "transit.example")

    def test_read_under_the_new_name_file_untouched(self):
        path = self.journal(source("transformation-required"))
        before = path.read_bytes()
        self.assertEqual(results.read(path)[0]["state"], "remediation-required")
        self.assertEqual(
            decisions.read_journal(path)[0]["state"], "remediation-required"
        )
        self.assertEqual(path.read_bytes(), before)

    def test_same_decision_as_the_new_name(self):
        """*A source already repaired under the former name*: no second order."""
        for tail, expected in (((), "order"), ((CLOSING,), "refused")):
            with self.subTest(closed=bool(tail)):
                old = self.decide(
                    self.journal(source("transformation-required"), *tail)
                )
                new = self.decide(self.journal(source("remediation-required"), *tail))
                self.assertEqual(old, new)
                self.assertEqual(old, expected)

    def test_decisions_renders_the_new_name(self):
        """*Journal ancien*."""
        self.journal(source("transformation-required"))
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = cli.main(["decisions", "--results", str(self.dir), S])
        self.assertEqual(code, 0)
        self.assertIn("remediation-required", out.getvalue())
        self.assertNotIn("transformation-required", out.getvalue())
