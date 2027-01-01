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
        existing = [line("D", "2026-11-14T05:00:00Z", "rejected")]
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
        existing = [line("D", "2026-11-14T05:00:00Z", "rejected")]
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

    def test_a_repeated_state_under_another_playbook_is_kept_once(self):
        old = line("D", "2026-11-14T05:00:00Z", "rejected", ruleset="sha256:a")
        new = line("D", "2026-11-14T05:10:00Z", "rejected", ruleset="sha256:b")
        self.assertEqual(results.keep([old], [new])[0], [new])
        self.assertEqual(
            results.keep([old, new], [{**new, "ts": "2026-11-14T05:20:00Z"}])[0], []
        )

    def test_a_repeated_state_never_follows_a_decision_by_hand(self):
        hand = line(
            "D", "2026-11-14T05:00:00Z", "rejected", arbitration={"by": "j", "why": "w"}
        )
        new = line("D", "2026-11-14T05:10:00Z", "rejected", ruleset="sha256:b")
        self.assertEqual(results.keep([hand], [new])[0], [])


class PendingTest(unittest.TestCase):
    def due(self, *lines) -> bool:
        return bool(results.pending([{"digest": "D"}], list(lines), "sha256:b"))

    def test_what_a_changed_playbook_reopens(self):
        ts = "2026-11-14T05:00:00Z"
        old = line("D", ts, "rejected", ruleset="sha256:a")
        by = {"by": "j", "why": "w"}
        for name, lines, due in (
            ("never decided", [], True),
            ("refused", [old], True),
            ("sound", [{**old, "state": "direct-placement"}], True),
            ("same playbook", [{**old, "ruleset": "sha256:b"}], False),
            ("closed", [{**old, "reason": "uske/remediation-refused"}], True),
            ("arbitrated", [{**old, "arbitration": by}], False),
            ("imported", [{**old, "ts_origin": ts}], False),
            ("no playbook", [{**old, "ruleset": "none"}], False),
            ("abandoned", [{**old, "state": "abandoned"}], False),
            ("exception", [{**old, "state": "placed-by-exception"}], False),
            (
                "a placement is no decision",
                [{**old, "ruleset": "sha256:b"}, {**old, "placed": "sha256:p"}],
                False,
            ),
        ):
            with self.subTest(name):
                self.assertEqual(self.due(*lines), due)


class OverriddenTest(unittest.TestCase):
    def test_a_line_from_another_run_since_the_start_wins(self):
        existing = [line("D", "2026-11-14T05:10:00Z", "rejected")]
        new = [
            line("D", "2026-11-14T05:20:00Z", run="R"),
            line("E", "2026-11-14T05:20:00Z", run="R"),
        ]
        kept, refused = results.overridden(
            existing, new, run="R", since="2026-11-14T05:00:00Z"
        )
        self.assertEqual([x["digest"] for x in kept], ["E"])
        self.assertIn("D", refused[0])
        self.assertIn("rejected", refused[0])

    def test_a_line_from_another_named_run_wins(self):
        existing = [line("D", "2026-11-14T05:10:00Z", "rejected", run="Q")]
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
        existing = [line("D", "2026-11-14T05:10:00Z", "rejected")]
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
        existing = [line("D", "2026-11-14T04:59:59Z", "rejected")]
        new = [line("D", "2026-11-14T05:20:00Z", run="R")]
        kept, refused = results.overridden(
            existing, new, run="R", since="2026-11-14T05:00:00Z"
        )
        self.assertEqual(len(kept), 1)
        self.assertEqual(refused, [])
