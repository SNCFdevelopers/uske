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
