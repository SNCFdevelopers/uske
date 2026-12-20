"""The pure rules of the journal: what to keep of new lines, and what another run overrides."""

from __future__ import annotations

import unittest

from uske import results


def line(digest, ts, state="sound", run=None, **kw):
    return {
        "ts": ts,
        "ref": "r",
        "digest": digest,
        "state": state,
        "ruleset": "x",
        **({"run": run} if run else {}),
        **kw,
    }


class KeepTest(unittest.TestCase):
    def test_a_new_state_is_kept(self):
        existing = [line("D", "2026-11-14T05:00:00Z", "quarantine")]
        new = [
            line("D", "2026-11-14T05:10:00Z", "sound"),
            line("E", "2026-11-14T05:10:00Z"),
        ]
        kept, stale = results.keep(existing, new)
        self.assertEqual(kept, new)
        self.assertEqual(stale, [])

    def test_a_repeated_state_is_dropped(self):
        existing = [line("D", "2026-11-14T05:00:00Z")]
        kept, stale = results.keep(existing, [line("D", "2026-11-14T05:10:00Z")])
        self.assertEqual((kept, stale), ([], []))

    def test_an_older_line_is_stale_and_not_kept(self):
        existing = [line("D", "2026-11-14T05:00:00Z", "quarantine")]
        kept, stale = results.keep(
            existing, [line("D", "2026-11-14T04:00:00Z", "sound")]
        )
        self.assertEqual(kept, [])
        self.assertEqual(len(stale), 1)
        self.assertIn("stale: D", stale[0])
        self.assertIn("2026-11-14T05:00:00Z", stale[0])

    def test_a_new_placed_digest_is_kept_despite_the_repeated_state(self):
        existing = [line("D", "2026-11-14T05:00:00Z")]
        new = [line("D", "2026-11-14T05:10:00Z", placed="sha256:p")]
        kept, _ = results.keep(existing, new)
        self.assertEqual(kept, new)

    def test_an_already_recorded_placed_digest_is_dropped(self):
        existing = [line("D", "2026-11-14T05:00:00Z", placed="sha256:p")]
        kept, stale = results.keep(
            existing, [line("D", "2026-11-14T05:10:00Z", placed="sha256:p")]
        )
        self.assertEqual((kept, stale), ([], []))

    def test_lines_of_one_batch_see_each_other(self):
        new = [line("D", "2026-11-14T05:00:00Z"), line("D", "2026-11-14T05:01:00Z")]
        kept, _ = results.keep([], new)
        self.assertEqual(kept, new[:1])


class OverriddenTest(unittest.TestCase):
    def test_a_line_from_another_run_since_the_start_wins(self):
        existing = [line("D", "2026-11-14T05:10:00Z", "quarantine")]
        new = [
            line("D", "2026-11-14T05:20:00Z", run="R"),
            line("E", "2026-11-14T05:20:00Z", run="R"),
        ]
        kept, refused = results.overridden(
            existing, new, run="R", since="2026-11-14T05:00:00Z"
        )
        self.assertEqual([x["digest"] for x in kept], ["E"])
        self.assertIn("D", refused[0])
        self.assertIn("quarantine", refused[0])

    def test_a_line_from_another_named_run_wins(self):
        existing = [line("D", "2026-11-14T05:10:00Z", "quarantine", run="Q")]
        new = [line("D", "2026-11-14T05:20:00Z", run="R")]
        kept, refused = results.overridden(
            existing, new, run="R", since="2026-11-14T05:00:00Z"
        )
        self.assertEqual(kept, [])
        self.assertEqual(len(refused), 1)

    def test_lines_of_the_same_run_never_conflict(self):
        existing = [line("D", "2026-11-14T05:10:00Z", run="R")]
        new = [line("D", "2026-11-14T05:20:00Z", run="R", placed="sha256:p")]
        kept, refused = results.overridden(
            existing, new, run="R", since="2026-11-14T05:00:00Z"
        )
        self.assertEqual(len(kept), 1)
        self.assertEqual(refused, [])

    def test_a_placement_line_is_never_refused(self):
        existing = [line("D", "2026-11-14T05:10:00Z", "quarantine")]
        new = [
            line("D", "2026-11-14T05:20:00Z", run="R", placed="sha256:p"),
            line("E", "2026-11-14T05:20:00Z", run="R"),
        ]
        kept, refused = results.overridden(
            existing, new, run="R", since="2026-11-14T05:00:00Z"
        )
        self.assertEqual([x["digest"] for x in kept], ["D", "E"])
        self.assertEqual(refused, [])

    def test_a_line_before_the_start_is_not_a_conflict(self):
        existing = [line("D", "2026-11-14T04:59:59Z", "quarantine")]
        new = [line("D", "2026-11-14T05:20:00Z", run="R")]
        kept, refused = results.overridden(
            existing, new, run="R", since="2026-11-14T05:00:00Z"
        )
        self.assertEqual(len(kept), 1)
        self.assertEqual(refused, [])


class JudgedReport(unittest.TestCase):
    """The report handed to knock is the digest's own judgment, never a closing line's."""

    def test_the_last_own_judgment_wins(self):
        from uske import gate

        lines = [
            {"digest": "sha256:a", "state": "remediation-required", "report": "r/1.md"},
            {"digest": "sha256:a", "state": "direct-placement", "placed": "sha256:p"},
            {
                "digest": "sha256:a",
                "state": "quarantine",
                "report": "r/held.md",
                "rebuilt": "sha256:h",
            },
            {"digest": "sha256:b", "state": "direct-placement", "report": "r/b.md"},
        ]
        self.assertEqual(gate.judged_report(lines, "sha256:a"), "r/1.md")
        self.assertEqual(gate.judged_report(lines, "sha256:c"), None)
        self.assertEqual(
            gate.report_json("reports/p/d/20261220.md"), "reports/p/d/20261220.json"
        )
