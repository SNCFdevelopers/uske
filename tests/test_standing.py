"""The images already placed: which ones a changed playbook reaches, and the verdicts due."""

from __future__ import annotations

import unittest

from uske import results, standing

OLD, NEW = "sha256:old", "sha256:new"
S, P, Q = "sha256:source", "sha256:placed", "sha256:other"
APP = "r.example/app"


def line(digest=S, state="direct-placement", ruleset=OLD, **kw):
    return {
        "ts": "2026-12-19T10:00:00Z",
        "ref": "r",
        "digest": digest,
        "state": state,
        "ruleset": ruleset,
        **kw,
    }


def judged(digest=S, report="a", **kw):
    return line(digest, report=report, **kw)


def placement(placed=P, destination=APP, report="a", **kw):
    return line(placed=placed, destination=destination, report=report, **kw)


def results_of(lines):
    return [
        (v.image.destination, v.image.digest, v.result) for v in standing.due(lines)
    ]


class ToReplay(unittest.TestCase):
    def test_only_a_placed_image_under_another_playbook(self):
        lines = [judged(), placement()]
        self.assertEqual([p.judged for p in standing.to_replay(lines, NEW)], [S])
        self.assertEqual(standing.to_replay(lines, OLD), [])
        self.assertEqual(standing.to_replay([judged()], NEW), [])

    def test_one_judgment_for_two_destinations(self):
        lines = [judged(), placement(), placement(Q, "r.example/two")]
        self.assertEqual(len(standing.to_replay(lines, NEW)), 1)

    def test_a_held_image_is_judged_by_its_own_digest(self):
        lines = [
            judged(state="remediation-required"),
            judged(P, "b", source=S),
            placement(report="b"),
        ]
        [image] = standing.to_replay(lines, NEW)
        self.assertEqual(image.judged, P)
        self.assertEqual(standing.last_report(lines, P), "b")

    def test_a_reopened_source_does_not_shield_what_was_built_from_it(self):
        reopened = line(state="inconclusive", reason="uske/reopened", ruleset="none")
        held = [judged(), judged(P, "b", source=S), placement(report="b"), reopened]
        self.assertEqual([p.judged for p in standing.to_replay(held, NEW)], [P])


class Due(unittest.TestCase):
    def test_nothing_is_due_after_the_placement(self):
        self.assertEqual(standing.due([judged(), placement()]), [])

    def test_each_destination_gets_its_verdict(self):
        lines = [
            judged(),
            placement(),
            placement(Q, "r.example/two"),
            judged(report="b", state="rejected", ruleset=NEW, standing=True),
        ]
        self.assertEqual(
            results_of(lines), [(APP, P, "FAILED"), ("r.example/two", Q, "FAILED")]
        )
        lines.append(line(signed=P, destination=APP, report="b"))
        self.assertEqual(results_of(lines), [("r.example/two", Q, "FAILED")])

    def test_a_doubt_is_never_signed(self):
        doubt = judged(report="b", state="inconclusive", ruleset=NEW, standing=True)
        self.assertEqual(standing.due([judged(), placement(), doubt]), [])

    def test_a_doubt_does_not_hide_a_verdict_still_due(self):
        lines = [
            judged(),
            placement(),
            judged(report="b", state="rejected", ruleset=NEW, standing=True),
            judged(report="c", state="inconclusive", ruleset="z", standing=True),
        ]
        self.assertEqual(results_of(lines), [(APP, P, "FAILED")])

    def test_the_same_report_is_not_signed_twice(self):
        again = judged(ruleset=NEW, standing=True)
        self.assertEqual(standing.due([judged(), placement(), again]), [])

    def test_a_removed_image_is_owed_nothing(self):
        lines = [
            judged(),
            placement(),
            line(removed=P, destination=APP),
            judged(report="b", ruleset=NEW),
        ]
        self.assertEqual(standing.due(lines), [])


class ToRenew(unittest.TestCase):
    before = "2026-12-10T00:00:00Z"

    def owed(self, *lines):
        return [
            (r.image.digest, r.attempted_at)
            for r in standing.to_renew(list(lines), self.before)
        ]

    def test_the_age_is_the_analysis_s_not_the_line_s(self):
        old, limit = "2026-12-09T23:59:59Z", self.before
        self.assertEqual(self.owed(judged(analyzed_at=old), placement()), [(P, old)])
        self.assertEqual(self.owed(judged(analyzed_at=limit), placement()), [])
        # a playbook replayed later keeps the date of its findings
        replayed = judged(report="b", ruleset=NEW, standing=True, analyzed_at=old)
        self.assertEqual(
            self.owed(judged(analyzed_at=old), placement(), replayed), [(P, old)]
        )

    def test_each_placed_digest_is_analyzed_once(self):
        lines = [judged(), placement(), placement(destination="r.example/two"),
                 placement(Q, "r.example/two")]  # fmt: skip
        self.assertEqual(self.owed(*lines), [(P, ""), (Q, "")])

    def test_a_renewed_image_no_longer_follows_its_source(self):
        own = judged(
            P, "c", state="rejected", source=S, standing=True,
            analyzed_at="2026-12-19T10:00:00Z",
        )  # fmt: skip
        lines = [judged(analyzed_at="2026-01-01T00:00:00Z"), placement(), own]
        self.assertEqual(self.owed(*lines), [])
        self.assertEqual(results_of(lines), [(APP, P, "FAILED")])

    def test_a_doubt_is_renewed_at_any_age(self):
        fresh = judged(analyzed_at="2026-12-19T09:00:00Z")
        doubt = line(state="inconclusive", ruleset=NEW, standing=True)
        self.assertEqual(
            self.owed(fresh, placement(), doubt), [(P, "2026-12-19T09:00:00Z")]
        )

    def test_a_failed_analysis_leaves_the_verdict_in_force_and_waits_its_turn(self):
        old = judged(analyzed_at="2026-01-01T00:00:00Z")
        tried = line(P, state="inconclusive", source=S, standing=True, run="1")
        self.assertEqual(
            self.owed(old, placement(), tried), [(P, "2026-12-19T10:00:00Z")]
        )
        self.assertEqual(standing.due([old, placement(), tried]), [])
        # a playbook changed since is still replayed on the source's report
        [image] = standing.to_replay([old, placement(), tried], NEW)
        self.assertEqual(image.judged, S)

    def test_a_decision_by_hand_or_a_removal_ends_the_renewals(self):
        for last in (line(state="abandoned", ruleset="none"),
                     line(removed=P, destination=APP)):  # fmt: skip
            self.assertEqual(self.owed(judged(), placement(), last), [])

    def test_an_unfinished_attempt_asks_whether_the_image_is_there(self):
        """With a report too: regis writes one on an image it cannot pull."""
        tried = line(P, state="inconclusive", source=S, standing=True, run="1")
        for attempt in (tried, {**tried, "report": "b"}):
            lines = [judged(), placement(), attempt]
            [asked] = standing.unanalyzed(lines, "1")
            self.assertEqual((asked.result, asked.decision["report"]), ("PASSED", "a"))
            self.assertEqual(standing.unanalyzed(lines, "2"), [])
        concluded = {**tried, "state": "rejected", "report": "b"}
        self.assertEqual(
            standing.unanalyzed([judged(), placement(), concluded], "1"), []
        )
        answer = {"entries": [{"destination": APP, "digest": P, "status": "unchanged"}]}
        self.assertEqual(standing.from_signed(answer, lines, ts="t", run="1")[0], [])
        answer["entries"][0]["status"] = "absent"
        [gone] = standing.from_signed(answer, lines, ts="t", run="1")[0]
        self.assertEqual((gone["removed"], gone["digest"]), (P, S))


class FromSigned(unittest.TestCase):
    lines = (
        judged(),
        placement(),
        placement(Q, "r.example/two"),
        judged(report="b", state="rejected", ruleset=NEW, standing=True),
    )

    def answer(self, *entries):
        document = {
            "entries": [
                {"destination": d, "digest": p, "status": s, "message": "why"}
                for d, p, s in entries
            ]
        }
        return standing.from_signed(document, list(self.lines), ts="t", run="r")

    def test_what_knock_signed_or_did_not_find_is_recorded(self):
        found, problems = self.answer(
            (APP, P, "unchanged"), ("r.example/two", Q, "absent")
        )
        self.assertEqual(problems, [])
        signed, removed = found
        self.assertEqual((signed["signed"], signed["report"]), (P, "b"))
        self.assertEqual(
            (removed["removed"], removed["standing"]), (Q, True)
        )  # placed at APP still
        self.assertEqual(standing.due([*self.lines, *found]), [])

    def test_what_failed_stays_due(self):
        found, problems = self.answer(
            (APP, P, "refused"), ("r.example/two", Q, "failed")
        )
        self.assertEqual(found, [])
        self.assertEqual(len(problems), 2)


class Journal(unittest.TestCase):
    def test_every_analysis_of_a_placed_image_is_written_once(self):
        first = judged(P, "b", source=S, standing=True, run="1")
        self.assertEqual(results.keep([first], [dict(first)])[0], [])
        for again in ({"report": "c"}, {"run": "2"}):
            new = {**first, **again}
            self.assertEqual(results.keep([first], [new])[0], [new])

    def test_a_failed_renewal_is_not_an_attempt_to_repair_the_source(self):
        tried = line(P, state="inconclusive", source=S)
        self.assertEqual(results.attempts([tried], S), 1)
        self.assertEqual(results.attempts([{**tried, "standing": True}], S), 0)

    def test_a_record_is_written_once_and_decides_nothing(self):
        lines = [
            judged(),
            placement(),
            judged(report="b", state="rejected", ruleset=NEW, standing=True),
        ]
        signed = line(signed=P, destination=APP, report="b", state="rejected")
        self.assertEqual(results.keep(lines, [signed])[0], [signed])
        self.assertEqual(results.keep([*lines, signed], [signed])[0], [])
        self.assertEqual(results.last_verdicts([*lines, signed])[S], lines[-1])
        # a copy placed again after the same verdict adds no line
        self.assertEqual(results.keep(lines, [placement(run="2")])[0], [])


if __name__ == "__main__":
    unittest.main()
