"""`uske renew`: which images a pass takes, over the whole fleet."""

from __future__ import annotations

import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path

from tests.envelope import dumps
from uske import journal, policies, renewal

HERE = Path(__file__).parent
POLICIES = HERE / "fixtures" / "policies"
PLAYBOOKS = HERE / "fixtures" / "repo" / "playbooks"


def digest(n: int) -> str:
    return f"sha256:{n:064d}"


class Plan(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.results = Path(tmp.name)
        self.policies = [
            policies.load(POLICIES / f"{n}.yaml")
            for n in ("standard", "redistribution", "unknown")
        ]

    def place(self, policy: int, n: int, analyzed_at: str, failed_at: str = "") -> None:
        name = self.policies[policy].name
        base = {"ts": "2026-01-01T00:00:00Z", "ref": "r", "digest": digest(n),
                "state": "direct-placement", "ruleset": "sha256:a", "report": f"{n}"}  # fmt: skip
        lines = [{**base, "analyzed_at": analyzed_at},
                 {**base, "placed": digest(n + 100), "destination": "r.example/a"}]  # fmt: skip
        if failed_at:
            lines.append({**base, "ts": failed_at, "digest": digest(n + 100),
                          "state": "inconclusive", "standing": True})  # fmt: skip
        with (self.results / f"{name}.jsonl").open("a") as out:
            out.writelines(dumps(line) + "\n" for line in lines)

    def plan(self, limit: int) -> tuple[dict, list[str]]:
        return renewal.plan(
            self.policies, journal.open_store(self.results), PLAYBOOKS,
            "2026-06-01T00:00:00Z", limit,
        )  # fmt: skip

    def test_the_limit_is_for_the_fleet_oldest_first(self):
        self.place(0, 1, "2026-03-01T00:00:00Z")
        self.place(0, 2, "2026-01-01T00:00:00Z")
        self.place(1, 3, "2026-02-01T00:00:00Z")
        plan, _ = self.plan(2)
        self.assertEqual(
            {p["name"]: p["digests"] for p in plan["policies"]},
            {self.policies[0].name: digest(102), self.policies[1].name: digest(103)},
        )
        self.assertEqual(
            (plan["due"], plan["selected"], plan["oldest"]),
            (3, 2, "2026-01-01T00:00:00Z"),
        )

    def test_images_that_always_fail_do_not_hold_back_the_others(self):
        for n in (1, 2):
            self.place(0, n, "2026-01-01T00:00:00Z", failed_at="2026-06-01T00:00:00Z")
        self.place(1, 3, "2026-05-01T00:00:00Z")
        plan, _ = self.plan(2)
        self.assertIn(
            (self.policies[1].name, digest(103)),
            [(p["name"], p["digests"]) for p in plan["policies"]],
        )

    def test_a_policy_that_cannot_be_renewed_is_named_and_the_others_go_on(self):
        self.place(0, 1, "2026-01-01T00:00:00Z")
        self.place(2, 2, "2026-01-01T00:00:00Z")
        (self.results / f"{self.policies[1].name}.jsonl").write_text("not json\n")
        plan, problems = self.plan(9)
        self.assertEqual([p["name"] for p in plan["policies"]], [self.policies[0].name])
        self.assertEqual(plan["unreadable"], [self.policies[1].name])
        self.assertEqual(len(problems), 2)

    def test_the_age(self):
        now = datetime(2026, 6, 21, tzinfo=UTC)
        self.assertEqual(renewal.before("20d", now), "2026-06-01T00:00:00Z")
        self.assertEqual(renewal.before("12h", now), "2026-06-20T12:00:00Z")


if __name__ == "__main__":
    unittest.main()
