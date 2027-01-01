"""The subcommands one by one, then a screening replayed the way the workflow chains them.

`regis` and `knock` never run: a report is a JSON file written here, knock's plan is written
here in its ReconcilePlan shape, and "placing" is reading the approved plan.
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import re
import shutil
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path
from unittest import mock

import yaml

from tests.envelope import dumps, envelope
from tests.fakes.s3 import FakeS3
from uske import cli, journal, outcomes, policies, results

HERE = Path(__file__).parent
FIXTURES = HERE / "fixtures" / "policies"
ROOT = HERE / "fixtures" / "repo"
PLAYBOOKS = ROOT / "playbooks"
JOURNAL = ROOT / "policies" / "projets" / "a-4711" / "redis-7.journal.jsonl"
FULL = PLAYBOOKS / "standard.yaml"
LIGHT = PLAYBOOKS / "derogation.yaml"

D1 = "sha256:" + "1" * 64
D2 = "sha256:" + "2" * 64
D3 = "sha256:" + "3" * 64
S1 = "sha256:" + "a" * 64  # held-image digests
S2 = "sha256:" + "b" * 64
S3 = "sha256:" + "c" * 64


def run(*argv: str) -> tuple[int, object]:
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        code = cli.main(list(argv))
    text = out.getvalue().strip()
    return code, json.loads(text) if text else None


# the fixture playbooks' tier names -> their `id`, which is all uske reads
TIER_IDS = {
    "Direct placement": "direct-placement",
    "Remediation required, then placement": "remediation-required",
    "Rejected": "rejected",
}


def report(tier: str | None, rules: list[dict] | None = None) -> dict:
    """What regis writes on `tier`, its conclusion included."""
    rules = rules or []
    result = {"tier": tier, "rules": rules, "conclusion": conclusion(tier, rules)}
    if tier in TIER_IDS:
        result["tier_id"] = TIER_IDS[tier]
    return {"playbooks": [result]}


def conclusion(tier: str | None, rules: list[dict]) -> str:
    """regis's own rule (regis/core/domain/playbook/conclusion.py)."""
    accepts = tier == "Direct placement"
    critical = {r["status"] for r in rules if r["level"] == "critical"}
    if tier and not accepts and "failed" in critical:
        return "refused"
    if "incomplete" in critical or any(r["status"] == "error" for r in rules):
        return "inconclusive"
    return "accepted" if accepts else "refused"


SECRET_FAILED = {
    "slug": "no-secret",
    "level": "critical",
    "passed": False,
    "status": "failed",
}
CVE_FAILED = {
    "slug": "cve-critical-os-fixable",
    "level": "critical",
    "passed": False,
    "status": "failed",
}
SECRET_INCOMPLETE = {
    "slug": "no-secret",
    "level": "critical",
    "passed": False,
    "status": "incomplete",
}


def now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


class Workdir(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.results = self.tmp / "results"

    def tearDown(self):
        self._tmp.cleanup()

    def write(self, name: str, value) -> str:
        path = self.tmp / name
        path.write_text(json.dumps(value))
        return str(path)

    def report_file(self, value) -> str:
        """A report at the name uske would keep it under: the sha256 of its content."""
        name = hashlib.sha256(json.dumps(value).encode()).hexdigest()
        return self.write(f"{name}.json", value)

    def classify(
        self,
        playbook: Path,
        ref: str,
        digest: str,
        value,
        regis_exit: int = 0,
        *extra: str,
    ) -> dict:
        path = (
            self.report_file(value)
            if value is not None
            else str(self.tmp / "absent.json")
        )
        code, line = run(
            "classify",
            "--playbook",
            str(playbook),
            "--ref",
            ref,
            "--digest",
            digest,
            "--report",
            path,
            "--regis-exit",
            str(regis_exit),
            *extra,
        )
        self.assertEqual(code, 0)
        return line


class ListAndResolve(unittest.TestCase):
    def test_list_skips_broken_file_and_exits_0(self):
        code, found = run("list", "--policies", str(FIXTURES))
        self.assertEqual(code, 0)
        self.assertEqual(
            {p["name"] for p in found},
            {"fixture-standard", "fixture-redistribution", "fixture-unknown"},
        )

    def test_each_regime_gets_its_playbook(self):
        for fixture in ("standard", "redistribution"):
            code, out = run(
                "resolve",
                "--policy",
                str(FIXTURES / f"{fixture}.yaml"),
                "--playbooks",
                str(PLAYBOOKS),
            )
            self.assertEqual(code, 0)
            self.assertEqual(
                Path(out["playbook"]), (PLAYBOOKS / f"{fixture}.yaml").resolve()
            )

    def test_derogation_uses_the_light_tier(self):
        code, out = run(
            "resolve",
            "--policy",
            str(ROOT / "policies/projets/a-4711/redis-7.yaml"),
            "--playbooks",
            str(PLAYBOOKS),
        )
        self.assertEqual(code, 0)
        self.assertEqual(Path(out["playbook"]), LIGHT)

    def test_unknown_regime_has_no_playbook(self):
        code, out = run("resolve", "--policy", str(FIXTURES / "unknown.yaml"))
        self.assertEqual((code, out["playbook"]), (0, None))

    def test_unreadable_policy_is_a_technical_failure(self):
        code, _ = run("resolve", "--policy", str(FIXTURES / "broken.yaml"))
        self.assertEqual(code, 1)


class Classify(Workdir):
    def test_known_tiers(self):
        self.assertEqual(
            self.classify(LIGHT, "r:1", D1, report("Direct placement"))["state"],
            "direct-placement",
        )
        line = self.classify(LIGHT, "r:1", D1, report("Rejected", [SECRET_FAILED]))
        self.assertEqual(
            (line["state"], line["reason"]), ("rejected", "secrets/verified-secrets")
        )
        line = self.classify(
            FULL, "r:1", D1, report("Remediation required, then placement")
        )
        self.assertEqual(line["state"], "remediation-required")

    def test_fail_closed(self):
        cases = {
            "no conclusion": (
                {"playbooks": [{"tier_id": "direct-placement", "rules": []}]},
                0,
            ),
            "unknown conclusion": (
                {"playbooks": [{"conclusion": "approved", "rules": []}]},
                0,
            ),
            "incomplete critical rule": (
                report("Direct placement", [SECRET_INCOMPLETE]),
                0,
            ),
            "empty report": ({}, 0),
            "no report": (None, 0),
            "regis failed": (report("Direct placement"), 3),
        }
        for name, (value, regis_exit) in cases.items():
            with self.subTest(name):
                self.assertEqual(
                    self.classify(LIGHT, "r:1", D1, value, regis_exit)["state"],
                    "inconclusive",
                )

    def test_the_conclusion_decides_and_not_the_tier(self):
        """*The report does not accept the image*."""
        failed = [CVE_FAILED]
        for tier_id, conclusion, rules, wanted in (
            ("direct-placement", "refused", failed, ("rejected", "cve/cve-matching")),
            ("direct-placement", "inconclusive", [], ("inconclusive", "regis/tier-not-computed")),
            ("remediation-required", "refused", failed, ("remediation-required", "cve/cve-matching")),
            ("rejected", "refused", failed, ("rejected", "cve/cve-matching")),
            (None, "refused", [], ("rejected", None)),
            ("gold", "accepted", [], ("direct-placement", None)),
        ):  # fmt: skip
            with self.subTest(tier_id=tier_id, conclusion=conclusion):
                result = {"conclusion": conclusion, "rules": rules}
                if tier_id:
                    result["tier_id"] = tier_id
                line = self.classify(FULL, "r:1", D1, {"playbooks": [result]})
                self.assertEqual((line["state"], line.get("reason")), wanted)

    def test_a_rule_in_error_places_nothing(self):
        """regis does not conclude, whatever the level of the rule."""
        error = {"slug": "freshness", "level": "warning", "passed": False, "status": "error"}  # fmt: skip
        line = self.classify(FULL, "r:1", D1, report("Direct placement", [error]))
        self.assertEqual(
            (line["state"], line["reason"]), ("inconclusive", "freshness/age")
        )

    def test_at_admission_an_unfinished_critical_rule_waits(self):
        """regis refuses on the certain failure; uske, which places nothing either way, judges
        again rather than close the image on a partial report."""
        doubtful = report("Rejected", [CVE_FAILED, SECRET_INCOMPLETE])
        self.assertEqual(doubtful["playbooks"][0]["conclusion"], "refused")
        line = self.classify(FULL, "r:1", D1, doubtful)
        self.assertEqual(
            (line["state"], line["reason"]),
            ("inconclusive", "secrets/verified-secrets"),
        )

    def test_a_tier_missed_on_an_unfinished_rule_is_inconclusive(self):
        age_unread = {
            "slug": "freshness",
            "level": "warning",
            "passed": False,
            "status": "incomplete",
        }
        critical = {
            "slug": "cve-critical-os-fixable",
            "level": "critical",
            "passed": False,
            "status": "failed",
        }
        repair = "Remediation required, then placement"
        line = self.classify(FULL, "r:1", D1, report(repair, [age_unread]))
        self.assertEqual(
            (line["state"], line["reason"]),
            ("inconclusive", "uske/better-tier-missed:freshness/age"),
        )
        # a rule that did fail decides, whatever else did not finish
        line = self.classify(FULL, "r:1", D2, report(repair, [critical, age_unread]))
        self.assertEqual(
            (line["state"], line["reason"]),
            ("remediation-required", "cve/cve-matching"),
        )
        line = self.classify(
            FULL, "r:1", D3, report("Rejected", [SECRET_FAILED, age_unread])
        )
        self.assertEqual(line["state"], "rejected")

    def test_the_recorded_report_is_the_one_that_is_kept(self):
        kept = self.tmp / "kept"
        line = self.classify(
            LIGHT, "r:1", D1, report("Rejected", [SECRET_FAILED]), 0,
            "--keep-reports", str(kept), "--policy", str(FIXTURES / "standard.yaml"),
        )  # fmt: skip
        self.assertTrue(line["report"].startswith(f"reports/fixture-standard/{D1}/"))
        self.assertEqual(
            json.loads((kept / line["report"]).read_text()),
            report("Rejected", [SECRET_FAILED]),
        )

    def test_a_report_is_not_kept_without_its_policy(self):
        path = self.write("report.json", report("Direct placement"))
        code, _ = run(
            "classify", "--playbook", str(LIGHT), "--ref", "r:1", "--digest", D1,
            "--report", path, "--keep-reports", str(self.tmp / "kept"),
        )  # fmt: skip
        self.assertEqual(code, 1)

    def test_when_not_kept_the_read_path_is_recorded(self):
        line = self.classify(LIGHT, "r:1", D1, report("Rejected", [SECRET_FAILED]))
        self.assertTrue(line["report"].endswith(".json"))

    def test_an_unreadable_report_records_no_pointer(self):
        line = self.classify(LIGHT, "r:1", D1, None)
        self.assertNotIn("report", line)

    def test_ruleset_is_the_playbook_digest(self):
        line = self.classify(LIGHT, "r:1", D1, report("Direct placement"))
        self.assertRegex(line["ruleset"], r"^sha256:[0-9a-f]{64}$")

    def test_every_tier_of_the_real_playbooks_has_an_outcome(self):
        for path in (FULL, LIGHT):
            for tier in yaml.safe_load(path.read_text())["spec"]["tiers"]:
                with self.subTest(path=path.name, tier=tier["name"]):
                    if not tier.get("accepts"):
                        self.assertIn(tier["id"], outcomes.REFUSALS)


def plan(
    policy: str,
    ops: list[tuple[str, str]],
    kind: str = "import",
    transformed: bool | None = None,
    remediated: bool | None = None,
    staged: bool | None = None,
    transform_version: str | None = None,
) -> dict:
    """A ReconcilePlan as `knock reconcile --plan-out` writes it: (tag, source digest) per op."""
    extra = {} if transformed is None else {"transformed": transformed}
    if remediated is not None:
        extra["remediated"] = remediated
    if staged is not None:
        extra["staged"] = staged
    if transform_version is not None:
        extra["transformVersion"] = transform_version
    return {
        "apiVersion": "knock.io/v1alpha1",
        "kind": "ReconcilePlan",
        "operations": [
            {
                "policy": policy,
                "kind": kind,
                "destination": "harbor.example/shared-test/app",
                "tag": tag,
                "source": "harbor.example/producer/app",
                "sourceTag": tag,
                "sourceDigest": digest,
                **extra,
            }
            for tag, digest in ops
        ],
    }


def staged(policy: str, items: list[tuple[str, str, str]]) -> dict:
    """A StagedRebuilds as `knock reconcile --staged-out` writes it: (tag, source digest, held digest)."""
    return {
        "apiVersion": "knock.io/v1alpha1",
        "kind": "StagedRebuilds",
        "entries": [
            {
                "policy": policy,
                "import": "v1",
                "variant": "default",
                "kind": "import",
                "destination": "harbor.example/shared-test/app",
                "tag": tag,
                "source": "harbor.example/producer/app",
                "sourceTag": tag,
                "sourceDigest": source,
                "staged": "harbor.example/transit/shared-test/app",
                "stagedDigest": held,
                "aliases": [],
            }
            for tag, source, held in items
        ],
    }


class Pending(Workdir):
    def test_candidates_come_from_the_plan_by_digest(self):
        p = plan("fixture-redistribution", [("1.0", D1), ("latest", D1), ("1.1", D2)])
        p["operations"].append(
            {**p["operations"][0], "policy": "another-policy", "sourceDigest": D3}
        )
        _, todo = run(
            "pending",
            "--playbooks",
            str(PLAYBOOKS),
            "--policy",
            str(FIXTURES / "redistribution.yaml"),
            "--plan",
            self.write("plan.json", p),
            "--results",
            str(self.results),
        )
        self.assertEqual(
            [c["digest"] for c in todo], [D1, D2]
        )  # one per digest, this policy only
        self.assertEqual(todo[0]["target"], f"harbor.example/producer/app@{D1}")
        self.assertEqual(todo[0]["key"], "1" * 16)


class Prepare(Workdir):
    def test_admit_on_the_working_copy_only(self):
        policy = FIXTURES / "redistribution.yaml"
        out = self.tmp / "work" / "policy.yaml"
        run("prepare", "--policy", str(policy), "--out", str(out))
        self.assertIs(yaml.safe_load(out.read_text())["spec"]["admit"], True)
        self.assertNotIn("admit", yaml.safe_load(policy.read_text())["spec"])


class Record(Workdir):
    def test_directory_of_lines(self):
        linedir = self.tmp / "lines"
        linedir.mkdir()
        for digest in (D1, D2):
            (linedir / f"{digest[-4:]}.json").write_text(
                json.dumps(self.classify(LIGHT, "r:1", digest, None))
            )
        _, out = run(
            "record",
            "--policy",
            str(FIXTURES / "standard.yaml"),
            "--results",
            str(self.results),
            "--lines",
            str(linedir),
        )
        self.assertEqual(out, {"written": 2})

    def test_a_digest_judged_again_in_a_run_cites_its_own_report(self):
        """The policy relaunched under the same `run`: the first report is kept, and knock gets
        the second one, which the placement rests on."""
        policy = str(FIXTURES / "standard.yaml")
        kept = {}

        def judge(n, value):
            kept[n] = self.tmp / f"kept-{n}"
            line = self.classify(
                LIGHT, "r:1", D1, value, 0,
                "--keep-reports", str(kept[n]), "--policy", policy, "--run", "R",
            )  # fmt: skip
            self.write(f"l{n}.json", [line])
            return line["report"]

        def record(n):
            return run(
                "record", "--policy", policy, "--results", str(self.results),
                "--run", "R", "--since", "20261114T000000Z",
                "--lines", str(self.tmp / f"l{n}.json"), "--reports", str(kept[n]),
            )  # fmt: skip

        incomplete = report("Direct placement", [SECRET_INCOMPLETE])
        cited = [judge(1, incomplete)]
        self.assertEqual(record(1), (0, {"written": 1}))
        cited.append(judge(2, report("Direct placement")))
        self.assertEqual(record(2), (0, {"written": 1}))
        self.assertEqual(record(2), (0, {"written": 0}))  # the step is retried

        store = journal.open_store(self.results)
        lines = store.read("fixture-standard")
        self.assertEqual([x["report"] for x in lines], cited)
        self.assertEqual(store.report_keys(), sorted(cited))
        self.assertEqual(json.loads(store.get_report(cited[0])), incomplete)
        [op], missing = cli.attach_evidence(
            [{"sourceDigest": D1}], "sourceDigest", policies.load(policy), lines, store,
            self.tmp,
        )  # fmt: skip
        self.assertEqual(missing, [])
        self.assertEqual(
            json.loads((self.tmp / op["evidence"]["report"]).read_text()),
            report("Direct placement"),
        )

    def test_refusal_line_has_the_journal_keys(self):
        journal = [json.loads(l) for l in JOURNAL.read_text().splitlines() if l.strip()]
        refusal = next(l for l in journal if l["state"] == "rejected")
        line = self.classify(LIGHT, "r:1", D1, report("Rejected", [SECRET_FAILED]))
        self.assertEqual(set(line), set(refusal))

    def test_append_only_and_repeat_suppressed(self):
        policy = str(FIXTURES / "standard.yaml")
        first = self.classify(LIGHT, "r:1", D1, None)
        self.assertEqual(
            run(
                "record",
                "--policy",
                policy,
                "--results",
                str(self.results),
                "--lines",
                self.write("a.json", [first]),
            )[1],
            {"written": 1},
        )
        before = (self.results / "fixture-standard.jsonl").read_text()
        again = self.classify(LIGHT, "r:1", D1, None)
        self.assertEqual(
            run(
                "record",
                "--policy",
                policy,
                "--results",
                str(self.results),
                "--lines",
                self.write("b.json", [again]),
            )[1],
            {"written": 0},
        )
        placed = self.classify(LIGHT, "r:1", D1, report("Direct placement"))
        run(
            "record",
            "--policy",
            policy,
            "--results",
            str(self.results),
            "--lines",
            self.write("c.json", placed),
        )
        after = (self.results / "fixture-standard.jsonl").read_text()
        self.assertTrue(after.startswith(before))
        self.assertEqual(len(after.splitlines()), 2)

    def record_lines(self, lines) -> tuple[int, object]:
        return run(
            "record",
            "--policy",
            str(FIXTURES / "standard.yaml"),
            "--results",
            str(self.results),
            "--lines",
            self.write("in.json", lines),
        )

    def test_the_lines_of_a_directory_are_written_by_time(self):
        # two variants of one source, refused seconds apart: the files' names say nothing of it
        held = self.tmp / "held"
        held.mkdir()
        for name, second, version in (("a", "09", "v2"), ("b", "08", "v1")):
            line = {
                "ts": f"2026-10-10T00:00:{second}Z",
                "ref": "r:1",
                "digest": D1,
                "state": "rejected",
                "ruleset": "x",
                "reason": "uske/transformation-refused",
                "transform_version": version,
            }
            (held / f"{name}.json").write_text(json.dumps(line))
        code, _ = run(
            "record",
            "--policy",
            str(FIXTURES / "standard.yaml"),
            "--results",
            str(self.results),
            "--lines",
            str(held),
        )
        self.assertEqual(code, 0)
        written = (self.results / "fixture-standard.jsonl").read_text()
        self.assertLess(written.index('"v1"'), written.index('"v2"'))

    def test_a_new_line_with_an_unreadable_ts_is_refused(self):
        self.results.mkdir(exist_ok=True)
        journal = self.results / "fixture-standard.jsonl"
        journal.write_text(
            dumps(
                {"ts": "2026-01-01T00:00:00Z", "digest": D1, "state": "inconclusive"},
                "fixture-standard",
            )
            + "\n"
        )
        before = journal.read_text()
        for bad in (
            "2026-10-10",
            None,
            "2026-10-10T00:00:00.5Z",
            "2026-10-10T00:00:00+00:00",
        ):
            line = {
                "ts": bad,
                "ref": "r:1",
                "digest": D1,
                "state": "rejected",
                "ruleset": "x",
            }
            self.assertEqual(self.record_lines([line])[0], 1)
            self.assertEqual(journal.read_text(), before)
        self.assertEqual(
            self.record_lines([{"ref": "r:1", "digest": D1, "state": "rejected"}])[0],
            1,
        )

    def test_the_guard_compares_with_the_newest_ts_not_the_last_line(self):
        self.results.mkdir(exist_ok=True)
        journal = self.results / "fixture-standard.jsonl"
        rows = [
            {
                "ts": "2026-03-01T00:00:00Z",
                "digest": D1,
                "state": "remediation-required",
            },
            {"ts": "2026-05-01T00:00:00Z", "digest": D1, "state": "rejected"},
            {"ts": "2026-01-01T00:00:00Z", "digest": D1, "state": "abandoned"},
        ]  # added by hand, backdated
        journal.write_text("".join(dumps(r, "fixture-standard") + "\n" for r in rows))
        replay = {**rows[0], "ref": "r:1", "ruleset": "x"}
        self.assertEqual(self.record_lines([replay]), (0, {"written": 0, "stale": 1}))
        self.assertEqual(len(journal.read_text().splitlines()), 3)


class Screening(Workdir):
    """A screening as the CronWorkflow runs it: knock's plan in, the approved plan out."""

    POLICY = "fixture-redistribution"

    def screening(
        self,
        policy_file: Path,
        ops: list[tuple[str, str]],
        verdicts: dict,
        name: str | None = None,
    ):
        policy = str(policy_file)
        plan_file = self.write("plan.json", plan(name or self.POLICY, ops))
        _, todo = run(
            "pending",
            "--playbooks",
            str(PLAYBOOKS),
            "--policy",
            policy,
            "--plan",
            plan_file,
            "--results",
            str(self.results),
        )
        _, resolved = run("resolve", "--policy", policy, "--playbooks", str(PLAYBOOKS))
        calls = len(todo) if resolved["playbook"] else 0
        lines = []
        for c in todo:
            if resolved["playbook"]:
                lines.append(
                    self.classify(
                        Path(resolved["playbook"]),
                        c["ref"],
                        c["digest"],
                        verdicts[c["digest"]],
                    )
                )
            else:
                _, line = run("classify", "--ref", c["ref"], "--digest", c["digest"])
                lines.append(line)
        if lines:
            run(
                "record",
                "--policy",
                policy,
                "--results",
                str(self.results),
                "--lines",
                self.write("lines.json", lines),
            )
        out = self.tmp / "approved.json"
        _, approved = run(
            "approve",
            "--policy",
            policy,
            "--plan",
            plan_file,
            "--results",
            str(self.results),
            "--out",
            str(out),
        )
        applied = [op["tag"] for op in json.loads(out.read_text())["operations"]]
        return calls, {"approved": approved["approved"]}, applied

    def results_of(self, name: str) -> list[dict]:
        path = self.results / f"{name}.jsonl"
        return results.read(path) if path.exists() else []

    def test_two_policies_each_get_their_playbook(self):
        self.screening(
            FIXTURES / "redistribution.yaml",
            [("1.0", D1)],
            {D1: report("Direct placement")},
        )
        self.screening(
            FIXTURES / "standard.yaml",
            [("1.0", D1)],
            {D1: report("Direct placement")},
            "fixture-standard",
        )
        light = self.results_of("fixture-redistribution")[0]["ruleset"]
        full = self.results_of("fixture-standard")[0]["ruleset"]
        self.assertNotEqual(light, full)

    def test_only_direct_placement_is_approved(self):
        ops = [("1.0", D1), ("1.1", D2), ("1.2", D3)]
        verdicts = {
            D1: report("Remediation required, then placement"),
            D2: report("Rejected", [SECRET_FAILED]),
            D3: report("Rejected", [SECRET_INCOMPLETE]),
        }
        _, approved, applied = self.screening(
            FIXTURES / "standard.yaml", ops, verdicts, "fixture-standard"
        )
        self.assertEqual((approved, applied), ({"approved": 0}, []))
        self.assertEqual(
            [l["state"] for l in self.results_of("fixture-standard")],
            ["remediation-required", "rejected", "inconclusive"],
        )

    def test_unknown_regime_never_calls_regis(self):
        calls, approved, _ = self.screening(
            FIXTURES / "unknown.yaml", [("1", D1)], {}, "fixture-unknown"
        )
        self.assertEqual((calls, approved), (0, {"approved": 0}))
        line = self.results_of("fixture-unknown")[0]
        self.assertEqual((line["state"], line["ruleset"]), ("inconclusive", "none"))

    def test_policy_without_candidate_records_nothing(self):
        _, out = run(
            "record",
            "--policy",
            str(FIXTURES / "standard.yaml"),
            "--results",
            str(self.results),
            "--lines",
            str(self.tmp / "no-such-dir"),
        )
        self.assertEqual(out, {"written": 0})

    def test_empty_plan_does_nothing(self):
        self.screening(
            FIXTURES / "redistribution.yaml",
            [("1.0", D1)],
            {D1: report("Direct placement")},
        )
        calls, approved, applied = self.screening(
            FIXTURES / "redistribution.yaml", [], {}
        )
        self.assertEqual((calls, approved, applied), (0, {"approved": 0}, []))
        self.assertEqual(len(self.results_of(self.POLICY)), 1)

    def test_inconclusive_is_retried_and_approved(self):
        ops = [("1.0", D1)]
        self.screening(
            FIXTURES / "redistribution.yaml",
            ops,
            {D1: report("Direct placement", [SECRET_INCOMPLETE])},
        )
        calls, approved, applied = self.screening(
            FIXTURES / "redistribution.yaml", ops, {D1: report("Direct placement")}
        )
        self.assertEqual((calls, approved, applied), (1, {"approved": 1}, ["1.0"]))

    def test_failed_placement_is_approved_again_without_regis(self):
        ops = [("1.0", D1)]
        self.screening(
            FIXTURES / "redistribution.yaml", ops, {D1: report("Direct placement")}
        )
        # knock failed to apply: the op is back in the next plan, already judged
        calls, _, applied = self.screening(FIXTURES / "redistribution.yaml", ops, {})
        self.assertEqual((calls, applied), (0, ["1.0"]))

    def test_republished_tag_is_withheld_until_judged(self):
        policy = FIXTURES / "redistribution.yaml"
        self.screening(policy, [("1.0", D1)], {D1: report("Direct placement")})
        _, _, applied = self.screening(
            policy, [("1.0", D2)], {D2: report("Rejected", [SECRET_FAILED])}
        )
        self.assertEqual(
            applied, []
        )  # the new digest is refused: nothing to apply for 1.0


class Attempts(unittest.TestCase):
    def test_counts_held_images_since_the_last_line_on_the_source(self):
        held = lambda digest: {"digest": digest, "state": "inconclusive", "source": D1}
        own = {"digest": D1, "state": "remediation-required"}
        self.assertEqual(results.attempts([own, held(S1), held(S2)], D1), 2)
        self.assertEqual(results.attempts([own, held(S1), own, held(S2)], D1), 1)
        self.assertEqual(results.attempts([own, held(S1)], D2), 0)
        repaired = {"digest": S2, "state": "direct-placement", "source": D1}
        self.assertEqual(
            results.attempts([own, held(S1), repaired], D1), 1
        )  # a verdict is not an attempt

    def test_a_line_carries_its_source_and_its_rebuild(self):
        line = results.ResultLine(
            ts="t",
            ref="r",
            digest=D1,
            state="rejected",
            ruleset="x",
            source=D2,
            rebuilt=S1,
        )
        self.assertEqual(
            (line.to_dict()["source"], line.to_dict()["rebuilt"]), (D2, S1)
        )


class Read(unittest.TestCase):
    def test_a_raw_line_separator_inside_a_value_stays_in_its_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "p.jsonl"
            line = {
                "ts": "2026-10-01T00:00:00Z",
                "digest": D1,
                "state": "rejected",
                "reason": "a\u2028b",
            }
            path.write_text(dumps(line) + "\r\n\n", "utf-8")
            self.assertEqual(results.read(path), [line])


class Rebuild(Workdir):
    """The second gate: a source to repair is rebuilt, its output judged, then promoted or closed."""

    POLICY = str(FIXTURES / "standard.yaml")
    NAME = "fixture-standard"
    SOURCE = "harbor.example/producer/app:1.0"
    HELD = "harbor.example/transit/shared-test/app:1.0"
    # a critical CVE with a fix: the tier says repair, and `cve-critical-os-fixable` is curable (standard)
    REPAIR = report("Remediation required, then placement", [CVE_FAILED])

    def record(self, name: str, lines) -> int:
        return run(
            "record",
            "--policy",
            self.POLICY,
            "--results",
            str(self.results),
            "--lines",
            self.write(name, lines),
        )[1]["written"]

    def judge_source(self, digest: str, value) -> None:
        self.record(
            f"src-{digest[-4:]}.json",
            self.classify(FULL, self.SOURCE, digest, value),
        )

    def approve(self, value: dict, *extra: str) -> tuple[dict, list[str]]:
        out = self.tmp / "approved.json"
        _, result = run(
            "approve",
            "--policy",
            self.POLICY,
            "--plan",
            self.write("plan.json", value),
            "--results",
            str(self.results),
            "--out",
            str(out),
            *extra,
        )
        return result, [op["tag"] for op in json.loads(out.read_text())["operations"]]

    def journal(self) -> list[dict]:
        path = self.results / f"{self.NAME}.jsonl"
        return results.read(path)

    def pending_held(self, value: dict | None) -> list[dict]:
        path = (
            self.write("staged.json", value)
            if value is not None
            else str(self.tmp / "absent.json")
        )
        return run(
            "pending",
            "--playbooks",
            str(PLAYBOOKS),
            "--policy",
            self.POLICY,
            "--staged",
            path,
            "--results",
            str(self.results),
        )[1]

    def approve_held(self, value: dict | None) -> tuple[dict, list[dict]]:
        path = (
            self.write("staged.json", value)
            if value is not None
            else str(self.tmp / "absent.json")
        )
        out = self.tmp / "staged.approved.json"
        _, result = run(
            "approve",
            "--policy",
            self.POLICY,
            "--staged",
            path,
            "--results",
            str(self.results),
            "--out",
            str(out),
        )
        return result, json.loads(out.read_text())["entries"]

    def test_one_candidate_per_held_digest(self):
        value = staged(
            self.NAME, [("1.0", D1, S1), ("latest", D1, S1), ("1.1", D2, S2)]
        )
        value["entries"].append(
            {**value["entries"][0], "policy": "another-policy", "stagedDigest": S3}
        )
        todo = self.pending_held(value)
        self.assertEqual([c["digest"] for c in todo], [S1, S2])
        self.assertEqual(
            todo[0]["target"], f"harbor.example/transit/shared-test/app@{S1}"
        )
        self.assertEqual((todo[0]["source"], todo[0]["sourceRef"]), (D1, self.SOURCE))

    def test_no_staged_file_means_nothing_held(self):
        self.assertEqual(self.pending_held(None), [])
        self.assertEqual(self.approve_held(None), ({"approved": 0, "withheld": 0}, []))
        (self.tmp / "broken.json").write_text("{")
        self.assertEqual(
            run(
                "pending",
                "--playbooks",
                str(PLAYBOOKS),
                "--policy",
                self.POLICY,
                "--staged",
                str(self.tmp / "broken.json"),
                "--results",
                str(self.results),
            )[0],
            1,
        )  # unreadable is still a failure

    def test_a_source_to_repair_is_ordered_only_with_a_transit(self):
        self.judge_source(D1, self.REPAIR)
        for transformed in (True, False, None):  # a copy-only import is remediated too
            with self.subTest(transformed=transformed):
                value = plan(self.NAME, [("1.0", D1)], transformed=transformed)
                self.assertEqual(
                    self.approve(value, "--transit", "transit")[1], ["1.0"]
                )
                approved = json.loads((self.tmp / "approved.json").read_text())
                self.assertTrue(approved["operations"][0]["remediate"]["epoch"])
        rebuilt = plan(self.NAME, [("1.0", D1)], transformed=True)
        self.assertEqual(
            self.approve(rebuilt),
            (
                {
                    "approved": 0,
                    "ordered": 0,
                    "excepted": 0,
                    "staged": 0,
                    "discarded": {"no-transit": 1},
                },
                [],
            ),
        )
        self.assertEqual(
            self.approve(rebuilt, "--transit", "")[0]["discarded"], {"no-transit": 1}
        )  # what Argo passes when unset

    def test_without_a_transit_the_source_is_recorded_inconclusive(self):
        self.judge_source(D1, self.REPAIR)
        out = self.tmp / "approve-lines.json"
        self.approve(plan(self.NAME, [("1.0", D1)]), "--lines-out", str(out))
        [line] = json.loads(out.read_text())
        self.assertEqual(
            (line["digest"], line["state"], line["reason"]),
            (D1, "inconclusive", "uske/no-transit"),
        )

    def test_each_operation_hands_knock_the_report_its_source_was_judged_on(self):
        self.judge_source(D1, report("Direct placement"))
        result, tags = self.approve(plan(self.NAME, [("1.0", D1), ("1.0-alt", D1)]))
        self.assertEqual((result["approved"], tags), (2, ["1.0", "1.0-alt"]))
        ops = json.loads((self.tmp / "approved.json").read_text())["operations"]
        evidence = f"evidence/{self.NAME}/{D1.split(':')[-1]}.json"
        self.assertEqual({op["evidence"]["report"] for op in ops}, {evidence})
        self.assertEqual(
            json.loads((self.tmp / evidence).read_text()), report("Direct placement")
        )

    def test_without_its_report_the_source_is_withheld_and_judged_again(self):
        """knock refuses to admit without the report (report-missing): uske withholds the
        operation itself, and records the source inconclusive so the next screening judges it."""
        self.judge_source(D1, report("Direct placement"))
        Path(self.report_file(report("Direct placement"))).unlink()
        out = self.tmp / "approve-lines.json"
        result, tags = self.approve(
            plan(self.NAME, [("1.0", D1)]), "--lines-out", str(out)
        )
        self.assertEqual((result["discarded"], tags), ({"report-missing": 1}, []))
        [line] = json.loads(out.read_text())
        self.assertEqual(
            (line["digest"], line["state"], line["reason"]),
            (D1, "inconclusive", "uske/report-missing"),
        )

    def test_an_altered_report_withholds_every_operation_under_its_own_reason(self):
        self.judge_source(D1, report("Direct placement"))
        Path(self.report_file(report("Direct placement"))).write_text("{}")
        out = self.tmp / "approve-lines.json"
        result, tags = self.approve(
            plan(self.NAME, [("1.0", D1), ("latest", D1)]), "--lines-out", str(out)
        )
        self.assertEqual((result["discarded"], tags), ({"report-altered": 2}, []))
        self.assertFalse((self.tmp / "evidence").exists())
        [line] = json.loads(out.read_text())
        self.assertEqual(
            (line["digest"], line["state"], line["reason"]),
            (D1, "inconclusive", "uske/report-altered"),
        )

    def test_the_order_carries_the_screening_epoch(self):
        self.judge_source(D1, self.REPAIR)
        self.approve(
            plan(self.NAME, [("1.0", D1)]),
            "--transit",
            "t",
            "--epoch",
            "20261016T020000Z",
        )
        approved = json.loads((self.tmp / "approved.json").read_text())
        self.assertEqual(
            approved["operations"][0]["remediate"], {"epoch": "20261016T020000Z"}
        )

    def test_a_refusal_outside_the_repairable_rules_is_not_ordered(self):
        for rules in (
            [CVE_FAILED, SECRET_FAILED],
            [],
        ):  # mixed; or nothing failed at all
            with self.subTest(rules=rules):
                self.results = self.tmp / f"results-{len(rules)}"
                self.judge_source(
                    D1, report("Remediation required, then placement", rules)
                )
                self.assertEqual(
                    self.approve(plan(self.NAME, [("1.0", D1)]), "--transit", "t")[0][
                        "discarded"
                    ],
                    {"refused": 1},
                )

    def test_a_regime_without_curable_rules_orders_nothing(self):
        """*Same rule, different tracks*: `curable` lives in the track's playbook."""
        self.assertNotIn(
            "repairable", self.classify(LIGHT, self.SOURCE, D1, self.REPAIR)
        )
        self.assertTrue(self.classify(FULL, self.SOURCE, D1, self.REPAIR)["repairable"])

    def test_remediated_tag_upstream_fix_renews_the_order(self):
        """An upstream fix on a repaired tag (D11)."""
        self.judge_source(D1, report("Direct placement"))
        value = plan(self.NAME, [("1.0", D1)], remediated=True)
        result, tags = self.approve(
            value, "--transit", "t", "--epoch", "20261017T020000Z"
        )
        self.assertEqual(tags, ["1.0"])
        self.assertEqual(result["discarded"], {})
        approved = json.loads((self.tmp / "approved.json").read_text())
        self.assertEqual(
            approved["operations"][0]["remediate"], {"epoch": "20261017T020000Z"}
        )

    def test_remediated_tag_without_transit_is_withheld_inconclusive(self):
        """A repaired tag, without a transit."""
        self.judge_source(D1, report("Direct placement"))
        out = self.tmp / "approve-lines.json"
        result, tags = self.approve(
            plan(self.NAME, [("1.0", D1)], remediated=True), "--lines-out", str(out)
        )
        self.assertEqual(tags, [])
        self.assertEqual(result["discarded"], {"no-transit": 1})
        [line] = json.loads(out.read_text())
        self.assertEqual(
            (line["digest"], line["state"], line["reason"]),
            (D1, "inconclusive", "uske/no-transit"),
        )

    def test_remediated_tag_whose_new_source_is_refused_is_withheld(self):
        """A repaired tag whose new source is refused."""
        self.judge_source(D1, report("Rejected", [SECRET_FAILED]))
        result, tags = self.approve(
            plan(self.NAME, [("1.0", D1)], remediated=True), "--transit", "t"
        )
        self.assertEqual(tags, [])
        self.assertEqual(result["discarded"], {"refused": 1})

    def test_never_remediated_tag_is_handed_back_without_order(self):
        """A tag never repaired: no key, or the key set false, counts as unmarked."""
        self.judge_source(D1, report("Direct placement"))
        for remediated in (None, False):
            with self.subTest(remediated=remediated):
                value = plan(self.NAME, [("1.0", D1)], remediated=remediated)
                self.assertEqual(self.approve(value, "--transit", "t")[1], ["1.0"])
                approved = json.loads((self.tmp / "approved.json").read_text())
                self.assertNotIn("remediate", approved["operations"][0])

    def test_a_sound_source_is_approved_rebuilt_or_not(self):
        self.judge_source(D1, report("Direct placement"))
        for transformed in (True, False, None):
            with self.subTest(transformed=transformed):
                value = plan(self.NAME, [("1.0", D1)], transformed=transformed)
                self.assertEqual(self.approve(value)[1], ["1.0"])

    def judge_held(self, source: str, held: str, value) -> list[dict]:
        path = self.report_file(value)
        code, lines = run(
            "classify",
            "--playbook",
            str(FULL),
            "--ref",
            self.HELD,
            "--digest",
            held,
            "--report",
            path,
            "--source-ref",
            self.SOURCE,
            "--source-digest",
            source,
            "--epoch",  # a repaired image: built under an order
            "20261016T020000Z",
        )
        self.assertEqual(code, 0)
        return lines

    def test_a_held_image_names_both_its_source_ref_and_digest(self):
        path = self.write("held.json", self.REPAIR)
        base = [
            "classify",
            "--playbook",
            str(FULL),
            "--ref",
            self.HELD,
            "--digest",
            S1,
            "--report",
            path,
        ]
        self.assertEqual(run(*base, "--source-digest", D1)[0], 1)
        self.assertEqual(run(*base, "--source-ref", self.SOURCE)[0], 1)

    def test_both_lines_of_a_refused_rebuild_name_the_run(self):
        path = self.write("held-run.json", self.REPAIR)
        code, lines = run(
            "classify",
            "--playbook",
            str(FULL),
            "--ref",
            self.HELD,
            "--digest",
            S1,
            "--report",
            path,
            "--source-ref",
            self.SOURCE,
            "--source-digest",
            D1,
            "--run",
            "https://ci.example/runs/42",
        )
        self.assertEqual(code, 0)
        self.assertEqual([l["run"] for l in lines], ["https://ci.example/runs/42"] * 2)

    def test_no_run_writes_no_key(self):
        lines = self.judge_held(D1, S1, report("Direct placement"))
        self.assertNotIn("run", lines[0])

    def test_a_repaired_image_is_promoted_and_closes_nothing(self):
        self.judge_source(D1, self.REPAIR)
        lines = self.judge_held(D1, S1, report("Direct placement"))
        self.assertEqual(
            [(l["digest"], l["state"], l["source"]) for l in lines],
            [(S1, "direct-placement", D1)],
        )
        self.record("held.json", lines)
        value = staged(self.NAME, [("1.0", D1, S1), ("1.1", D2, S2)])
        result, kept = self.approve_held(value)
        self.assertEqual(result, {"approved": 1, "withheld": 0})
        evidence = f"evidence/{self.NAME}/{S1.split(':')[-1]}.json"
        # handed back as knock wrote it, with the report the held digest was judged on
        self.assertEqual(
            kept, [{**value["entries"][0], "evidence": {"report": evidence}}]
        )
        self.assertEqual(
            json.loads((self.tmp / evidence).read_text()), report("Direct placement")
        )

    def test_a_refused_rebuild_closes_its_source(self):
        self.judge_source(D1, self.REPAIR)
        lines = self.judge_held(D1, S1, self.REPAIR)
        held, closing = lines
        self.assertEqual(
            (held["digest"], held["state"], held["source"]),
            (S1, "remediation-required", D1),
        )
        self.assertEqual(
            (closing["digest"], closing["ref"], closing["state"], closing["reason"]),
            (D1, self.SOURCE, "rejected", "uske/remediation-refused"),
        )
        self.assertEqual(
            (closing["rebuilt"], closing["ruleset"], closing["report"]),
            (S1, held["ruleset"], held["report"]),
        )
        self.assertEqual(self.record("held.json", lines), 2)
        self.assertEqual(
            self.record("held-again.json", lines), 0
        )  # replaying the second gate adds nothing
        self.assertEqual(
            self.approve_held(staged(self.NAME, [("1.0", D1, S1)])),
            ({"approved": 0, "withheld": 0}, []),
        )  # a refused rebuild is never promoted
        rebuilt = plan(self.NAME, [("1.0", D1)], transformed=True)
        self.assertEqual(
            self.approve(rebuilt, "--transit", "transit"),
            (
                {
                    "approved": 0,
                    "ordered": 0,
                    "excepted": 0,
                    "staged": 0,
                    "discarded": {"refused": 1},
                },
                [],
            ),
        )
        todo = run(
            "pending",
            "--playbooks",
            str(PLAYBOOKS),
            "--policy",
            self.POLICY,
            "--plan",
            self.write("plan.json", rebuilt),
            "--results",
            str(self.results),
        )[1]
        self.assertEqual(todo, [])  # a closed source is not judged again

    def test_a_first_gate_line_is_untouched(self):
        line = self.classify(FULL, self.SOURCE, D1, self.REPAIR)
        self.assertIsInstance(line, dict)
        self.assertNotIn("source", line)

    def test_a_silent_judge_is_retried_three_times_then_a_line_reopens(self):
        self.judge_source(D1, self.REPAIR)
        rebuilt = plan(self.NAME, [("1.0", D1)], transformed=True)
        for held in (S1, S2):
            lines = self.judge_held(D1, held, report("Rejected", [SECRET_INCOMPLETE]))
            self.assertEqual(
                [l["state"] for l in lines], ["inconclusive"]
            )  # nothing closes
            self.record(f"held-{held[-4:]}.json", lines)
            self.assertEqual(
                self.approve_held(staged(self.NAME, [("1.0", D1, held)])),
                ({"approved": 0, "withheld": 0}, []),
            )  # no verdict, no promotion
            self.assertEqual(self.approve(rebuilt, "--transit", "transit")[1], ["1.0"])
        self.record(
            "held-third.json",
            self.judge_held(D1, S3, report("Rejected", [SECRET_INCOMPLETE])),
        )
        self.assertEqual(
            self.approve(rebuilt, "--transit", "transit"),
            (
                {
                    "approved": 0,
                    "ordered": 0,
                    "excepted": 0,
                    "staged": 0,
                    "discarded": {"attempts-exhausted": 1},
                },
                [],
            ),
        )
        self.assertEqual(
            self.journal()[-1]["digest"], S3
        )  # nothing was written on the source

        reopen = {
            "ts": now(),
            "ref": self.SOURCE,
            "digest": D1,
            "state": "inconclusive",
            "ruleset": "none",
            "reason": "uske/reopened",
        }
        self.assertEqual(self.record("reopen.json", reopen), 1)
        todo = run(
            "pending",
            "--playbooks",
            str(PLAYBOOKS),
            "--policy",
            self.POLICY,
            "--plan",
            self.write("plan.json", rebuilt),
            "--results",
            str(self.results),
        )[1]
        self.assertEqual([c["digest"] for c in todo], [D1])
        self.judge_source(D1, self.REPAIR)
        self.assertEqual(self.approve(rebuilt, "--transit", "transit")[1], ["1.0"])

    def test_replaying_the_first_gate_does_not_reopen_a_closed_source(self):
        original = self.classify(FULL, self.SOURCE, D1, self.REPAIR)
        original["ts"] = "2026-01-01T00:00:00Z"  # judged long before the rebuild
        self.record("src.json", original)
        self.record("held.json", self.judge_held(D1, S1, self.REPAIR))
        self.assertEqual(self.record("src-again.json", original), 0)
        self.assertEqual(
            run(
                "record",
                "--policy",
                self.POLICY,
                "--results",
                str(self.results),
                "--lines",
                self.write("src-again.json", original),
            )[1],
            {"written": 0, "stale": 1},
        )
        self.assertEqual(self.journal()[-1]["reason"], "uske/remediation-refused")
        rebuilt = plan(self.NAME, [("1.0", D1)], transformed=True)
        self.assertEqual(self.approve(rebuilt, "--transit", "transit")[1], [])

    def test_repaired_images_do_not_exhaust_their_source(self):
        self.judge_source(D1, self.REPAIR)
        for held in (S1, S2, S3):
            self.record(
                f"held-{held[-4:]}.json",
                self.judge_held(D1, held, report("Direct placement")),
            )
        rebuilt = plan(self.NAME, [("1.0", D1)], transformed=True)
        self.assertEqual(self.approve(rebuilt, "--transit", "transit")[1], ["1.0"])

    def test_a_closed_source_reopens_by_the_same_line(self):
        self.judge_source(D1, self.REPAIR)
        self.record("held.json", self.judge_held(D1, S1, self.REPAIR))
        self.record(
            "reopen.json",
            {
                "ts": now(),
                "ref": self.SOURCE,
                "digest": D1,
                "state": "inconclusive",
                "ruleset": "none",
                "reason": "uske/reopened",
            },
        )
        self.judge_source(D1, self.REPAIR)
        rebuilt = plan(self.NAME, [("1.0", D1)], transformed=True)
        self.assertEqual(self.approve(rebuilt, "--transit", "transit")[1], ["1.0"])

    def test_a_sound_source_whose_rebuild_is_refused_is_closed_too(self):
        self.judge_source(D1, report("Direct placement"))
        self.record("held.json", self.judge_held(D1, S1, self.REPAIR))
        closing = self.journal()[-1]
        self.assertEqual(
            (closing["digest"], closing["reason"]), (D1, "uske/remediation-refused")
        )
        self.assertEqual(closing["state"], "rejected")
        rebuilt = plan(self.NAME, [("1.0", D1)], transformed=True)
        self.assertEqual(
            self.approve(rebuilt, "--transit", "transit")[1], []
        )  # closed, though the judge found it sound

    def test_a_rejected_rebuild_closes_its_source_too(self):
        self.judge_source(D1, self.REPAIR)
        lines = self.judge_held(D1, S1, report("Rejected", [SECRET_FAILED]))
        self.assertEqual(
            [(l["digest"], l["state"]) for l in lines],
            [(S1, "rejected"), (D1, "rejected")],
        )
        self.assertEqual(lines[1]["reason"], "uske/remediation-refused")
        self.record("held.json", lines)
        self.assertEqual(
            self.approve_held(staged(self.NAME, [("1.0", D1, S1)])),
            ({"approved": 0, "withheld": 0}, []),
        )

    def test_a_decided_held_image_is_not_judged_again(self):
        self.judge_source(D1, self.REPAIR)
        self.record("held.json", self.judge_held(D1, S1, report("Direct placement")))
        value = staged(self.NAME, [("1.0", D1, S1), ("1.1", D2, S2)])
        self.assertEqual([c["digest"] for c in self.pending_held(value)], [S2])

    def test_another_policy_s_held_images_are_never_handed_back(self):
        self.judge_source(D1, self.REPAIR)
        self.record("held.json", self.judge_held(D1, S1, report("Direct placement")))
        value = staged("another-policy", [("1.0", D1, S1)])
        self.assertEqual(self.approve_held(value), ({"approved": 0, "withheld": 0}, []))

    def test_a_sound_source_is_never_held_so_never_exhausted(self):
        self.judge_source(D1, report("Direct placement"))
        for transformed in (True, False):
            with self.subTest(transformed=transformed):
                value = plan(self.NAME, [("1.0", D1)], transformed=transformed)
                result, tags = self.approve(value)
                self.assertEqual((tags, result["ordered"]), (["1.0"], 0))


class Applied(Workdir):
    """What knock did, read back from its AppliedOperations (reconcile --applied-out)."""

    # Rebuild's steps, borrowed rather than inherited: inheriting would run its tests twice
    POLICY, NAME, SOURCE, HELD, REPAIR = (
        Rebuild.POLICY,
        Rebuild.NAME,
        Rebuild.SOURCE,
        Rebuild.HELD,
        Rebuild.REPAIR,
    )
    record = Rebuild.record
    judge_source = Rebuild.judge_source
    approve = Rebuild.approve
    journal = Rebuild.journal
    pending_held = Rebuild.pending_held

    def applied(self, operations: list[dict]) -> int:
        doc = {
            "apiVersion": "knock.io/v1alpha1",
            "kind": "AppliedOperations",
            "operations": operations,
        }
        return run(
            "record",
            "--policy",
            self.POLICY,
            "--results",
            str(self.results),
            "--applied",
            self.write("applied.json", doc),
        )[1]["written"]

    def op(self, **over: str) -> dict:
        return {
            "policy": self.NAME,
            "destination": "harbor.example/shared-test/app",
            "tag": "1.0",
            "kind": "imported",
            "sourceDigest": D1,
            **over,
        }

    def test_a_placement_links_the_source_to_the_placed_digest_once(self):
        self.judge_source(D1, report("Direct placement"))
        self.assertEqual(self.applied([self.op(writtenDigest=S1)]), 1)
        line = self.journal()[-1]
        self.assertEqual(
            (line["digest"], line["state"], line["placed"]),
            (D1, "direct-placement", S1),
        )
        self.assertEqual(
            self.applied([self.op(writtenDigest=S1)]), 0
        )  # replay adds nothing
        # the placement does not hide the verdict: a repaired source is still ordered again
        self.assertEqual(self.approve(plan(self.NAME, [("1.0", D1)]))[1], ["1.0"])

    def test_an_order_knock_could_not_honour_is_journaled(self):
        self.judge_source(D1, self.REPAIR)
        self.applied([self.op(kind="withheld", reason="remediation-undeclared")])
        line = self.journal()[-1]
        self.assertEqual(
            (line["state"], line["reason"]),
            ("rejected", "uske/remediation-undeclared"),
        )
        self.assertEqual(
            self.approve(plan(self.NAME, [("1.0", D1)]), "--transit", "t")[0][
                "discarded"
            ],
            {"refused": 1},
        )  # no new order until the source is reopened

    def test_an_unstaged_order_is_judged_again(self):
        self.judge_source(D1, self.REPAIR)
        self.applied([self.op(kind="withheld", reason="remediation-unstaged")])
        line = self.journal()[-1]
        self.assertEqual(
            (line["state"], line["reason"]), ("inconclusive", "uske/no-transit")
        )

    def test_a_missing_applied_file_means_nothing_applied(self):
        code, result = run(
            "record",
            "--policy",
            self.POLICY,
            "--results",
            str(self.results),
            "--applied",
            str(self.tmp / "absent.json"),
        )
        self.assertEqual((code, result), (0, {"written": 0}))

    def test_a_held_line_carries_the_order_s_epoch(self):
        path = self.write("held-epoch.json", report("Direct placement"))
        _, lines = run(
            "classify",
            "--playbook",
            str(FULL),
            "--ref",
            self.HELD,
            "--digest",
            S1,
            "--report",
            path,
            "--source-ref",
            self.SOURCE,
            "--source-digest",
            D1,
            "--epoch",
            "20261016T020000Z",
        )
        self.assertEqual(lines[0]["epoch"], "20261016T020000Z")
        self.assertNotIn(
            "repairable", lines[0]
        )  # a repaired image is never repaired again

    def promoted(self, value: dict) -> int:
        return run(
            "record",
            "--policy",
            self.POLICY,
            "--results",
            str(self.results),
            "--promoted",
            self.write("promoted.json", value),
        )[1]["written"]

    def test_a_promotion_links_the_source_to_the_promoted_digest_once(self):
        self.judge_source(D1, self.REPAIR)
        value = staged(self.NAME, [("1.0", D1, S1)])
        self.assertEqual(self.promoted(value), 1)
        line = self.journal()[-1]
        self.assertEqual(
            (line["digest"], line["state"], line["placed"]),
            (D1, "remediation-required", S1),
        )
        self.assertEqual(self.promoted(value), 0)  # replaying the step adds nothing
        # the placement does not hide the verdict: a later rebuild renews the order
        self.assertEqual(
            self.approve(plan(self.NAME, [("1.0", D1)]), "--transit", "t")[0][
                "ordered"
            ],
            1,
        )

    def test_another_policy_s_promotions_are_not_recorded(self):
        self.judge_source(D1, self.REPAIR)
        self.assertEqual(self.promoted(staged("another-policy", [("1.0", D1, S1)])), 0)

    def test_a_held_candidate_carries_its_epoch(self):
        value = staged(self.NAME, [("1.0", D1, S1)])
        value["entries"][0]["epoch"] = "e1"
        self.assertEqual(self.pending_held(value)[0]["epoch"], "e1")


class NothingHardcoded(unittest.TestCase):
    def test_no_fixture_identifier_in_code(self):
        words = {
            "fixture-standard",
            "fixture-redistribution",
            "producer/app",
            "shared-test",
            "hub",
            "public",
        }
        for path in (HERE.parent / "uske").glob("*.py"):
            text = path.read_text()
            for word in words:
                with self.subTest(file=path.name, word=word):
                    self.assertIsNone(re.search(rf"['\"]{re.escape(word)}['\"]", text))


if __name__ == "__main__":
    unittest.main()


class TransformationJudged(Workdir):
    """A rebuild whose transform alters behavior is held and judged (transformation-jugee)."""

    POLICY, NAME, SOURCE, HELD = (
        Rebuild.POLICY,
        Rebuild.NAME,
        Rebuild.SOURCE,
        Rebuild.HELD,
    )
    record = Rebuild.record
    judge_source = Rebuild.judge_source
    approve = Rebuild.approve
    journal = Rebuild.journal
    pending_held = Rebuild.pending_held
    REJECTED = report("Rejected", [SECRET_FAILED])

    def judge_held(self, value, *extra: str) -> list[dict]:
        code, lines = run(
            "classify",
            "--playbook",
            str(FULL),
            "--ref",
            self.HELD,
            "--digest",
            S1,
            "--report",
            self.write("held.json", value),
            "--source-ref",
            self.SOURCE,
            "--source-digest",
            D1,
            *extra,
        )
        self.assertEqual(code, 0)
        return lines

    def close(self, version: str = "v1") -> None:
        """The source is sound, its transformed image refused under `version`."""
        self.judge_source(D1, report("Direct placement"))
        self.record(
            "closing.json",
            self.judge_held(self.REJECTED, "--transform-version", version),
        )

    def test_a_staged_operation_is_handed_back_and_counted(self):
        self.judge_source(D1, report("Direct placement"))
        value = plan(self.NAME, [("1.0", D1)], staged=True, transform_version="v1")
        result, tags = self.approve(value, "--transit", "t")
        self.assertEqual(tags, ["1.0"])
        self.assertEqual((result["ordered"], result["staged"]), (0, 1))
        approved = json.loads((self.tmp / "approved.json").read_text())
        self.assertNotIn("remediate", approved["operations"][0])

    def test_without_a_transit_only_the_staged_operation_is_withheld(self):
        self.judge_source(D1, report("Direct placement"))
        self.judge_source(D2, report("Direct placement"))
        value = plan(self.NAME, [("1.0", D1), ("1.1", D2)])
        value["operations"][0].update(staged=True, transformVersion="v1")
        out = self.tmp / "approve-lines.json"
        result, tags = self.approve(value, "--lines-out", str(out))
        self.assertEqual(tags, ["1.1"])
        self.assertEqual(result["discarded"], {"no-transit": 1})
        [line] = json.loads(out.read_text())
        self.assertEqual(
            (line["digest"], line["state"], line["reason"]),
            (D1, "inconclusive", "uske/no-transit"),
        )

    def test_a_plan_without_the_key_counts_nothing_staged(self):
        self.judge_source(D1, report("Direct placement"))
        result, tags = self.approve(plan(self.NAME, [("1.0", D1)], transformed=True))
        self.assertEqual((tags, result["staged"]), (["1.0"], 0))

    def test_a_refused_transformed_image_does_not_close_as_a_remediation(self):
        lines = self.judge_held(self.REJECTED, "--transform-version", "v1")
        closing = lines[-1]
        self.assertEqual(
            (closing["digest"], closing["state"], closing["reason"]),
            (D1, "rejected", "uske/transformation-refused"),
        )
        self.assertEqual(closing["transform_version"], "v1")

    def test_a_refused_repaired_image_is_a_remediation_refusal_whatever_its_transform(
        self,
    ):
        lines = self.judge_held(
            self.REJECTED, "--epoch", "20261016T020000Z", "--transform-version", "v1"
        )
        self.assertEqual(lines[-1]["reason"], "uske/remediation-refused")
        self.assertNotIn("transform_version", lines[-1])

    def test_an_admitted_held_image_writes_no_closing_line(self):
        lines = self.judge_held(report("Direct placement"), "--transform-version", "v1")
        self.assertEqual([l["digest"] for l in lines], [S1])

    def test_a_refused_source_is_withheld_while_its_transform_is_unchanged(self):
        self.close("v1")
        for version in ("v1", None):  # unchanged, or absent from the plan
            with self.subTest(version=version):
                value = plan(
                    self.NAME, [("1.0", D1)], staged=True, transform_version=version
                )
                result, tags = self.approve(value, "--transit", "t")
                self.assertEqual(tags, [])
                self.assertEqual(result["discarded"], {"transformation-refused": 1})

    def test_a_refused_source_is_handed_back_once_its_transform_changes(self):
        self.close("v1")
        value = plan(self.NAME, [("1.0", D1)], staged=True, transform_version="v2")
        result, tags = self.approve(value, "--transit", "t")
        self.assertEqual((tags, result["staged"]), (["1.0"], 1))

    def test_a_refusal_line_without_a_version_keeps_the_source_withheld(self):
        self.judge_source(D1, report("Direct placement"))
        self.record("closing.json", self.judge_held(self.REJECTED))
        value = plan(self.NAME, [("1.0", D1)], staged=True, transform_version="v2")
        self.assertEqual(self.approve(value, "--transit", "t")[1], [])

    def test_held_images_left_without_a_verdict_exhaust_a_staged_operation(self):
        self.judge_source(D1, report("Direct placement"))
        self.record(
            "unjudged.json",
            [
                {
                    "ts": f"2026-11-08T00:00:0{i}Z",
                    "ref": self.HELD,
                    "digest": f"sha256:{i}",
                    "state": "inconclusive",
                    "ruleset": "none",
                    "source": D1,
                }
                for i in range(3)
            ],
        )
        value = plan(self.NAME, [("1.0", D1)], staged=True, transform_version="v1")
        result, tags = self.approve(value, "--transit", "t")
        self.assertEqual((tags, result["discarded"]), ([], {"attempts-exhausted": 1}))

    def test_a_held_candidate_carries_its_transform_version(self):
        value = staged(self.NAME, [("1.0", D1, S1), ("1.1", D2, S2)])
        value["entries"][0]["transformVersion"] = "v1"
        todo = self.pending_held(value)
        self.assertEqual([c.get("transformVersion") for c in todo], ["v1", ""])


def run_err(*argv: str) -> tuple[int, str]:
    err = io.StringIO()
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
        code = cli.main(list(argv))
    return code, err.getvalue()


class ObjectStore(Workdir):
    """`--results s3://…`: the subcommands read and write segments, not a file."""

    URL = "s3://uske/results"
    POLICY_FILE = str(FIXTURES / "redistribution.yaml")

    def setUp(self):
        super().setUp()
        self.fake = FakeS3()
        real = journal.S3Store
        patcher = mock.patch.object(
            journal, "S3Store", lambda url: real(url, client=self.fake)
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def segments(self) -> list[str]:
        return sorted(k for k in self.fake.objects if k.endswith(".jsonl"))

    def test_record_pending_and_approve_share_the_segments(self):
        p = plan("fixture-redistribution", [("1.0", D1)])
        plan_file = self.write("plan.json", p)
        base = ("--policy", self.POLICY_FILE, "--results", self.URL)
        _, todo = run(
            "pending", "--playbooks", str(PLAYBOOKS), *base, "--plan", plan_file
        )
        self.assertEqual([c["digest"] for c in todo], [D1])
        verdict = self.classify(LIGHT, "r:1", D1, report("Direct placement"))
        self.assertEqual(
            run("record", *base, "--lines", self.write("l.json", [verdict]))[1],
            {"written": 1},
        )
        self.assertEqual(len(self.segments()), 1)
        self.assertEqual(
            run("pending", "--playbooks", str(PLAYBOOKS), *base, "--plan", plan_file)[
                1
            ],
            [],
        )
        out = self.tmp / "approved.json"
        _, approved = run("approve", *base, "--plan", plan_file, "--out", str(out))
        # the report the line cites is not in the bucket: nothing to hand knock
        self.assertEqual(approved["approved"], 0)
        self.assertEqual(approved["discarded"], {"report-missing": 1})
        journal.open_store(self.URL).put_report(
            verdict["report"], json.dumps(report("Direct placement")).encode()
        )
        _, approved = run("approve", *base, "--plan", plan_file, "--out", str(out))
        self.assertEqual(approved["approved"], 1)
        [op] = json.loads(out.read_text())["operations"]
        self.assertEqual(
            json.loads((self.tmp / op["evidence"]["report"]).read_text()),
            report("Direct placement"),
        )

    def test_the_report_lands_before_the_segment_that_cites_it(self):
        kept = self.tmp / "kept"
        line = self.classify(
            LIGHT, "r:1", D1, report("Direct placement"), 0,
            "--keep-reports", str(kept), "--policy", self.POLICY_FILE, "--run", "R",
        )  # fmt: skip
        base = (
            "record", "--policy", self.POLICY_FILE, "--results", self.URL,
            "--run", "R", "--since", "20201114T050000Z",
            "--lines", self.write("l.json", [line]),
        )  # fmt: skip
        self.assertEqual(run(*base, "--reports", str(kept)), (0, {"written": 1}))
        key = f"results/{line['report']}"
        self.assertEqual(list(self.fake.objects), [key] + self.segments())
        line["state"] = "rejected"  # a new verdict, the same report already there
        self.write("l.json", [line])
        self.assertEqual(run(*base, "--reports", str(kept)), (0, {"written": 1}))
        self.assertEqual(len(self.fake.objects), 3)
        self.assertEqual(run(*base), (0, {"written": 0}))  # no --reports: lines only
        self.assertEqual(len(self.fake.objects), 3)

    def test_a_step_without_a_start_writes_nothing(self):
        verdict = self.classify(LIGHT, "r:1", D1, report("Direct placement"))
        code, err = run_err(
            "record", "--policy", self.POLICY_FILE, "--results", self.URL,
            "--run", "R", "--lines", self.write("l.json", [verdict]),
        )  # fmt: skip
        self.assertEqual(code, 1)
        self.assertIn("record --run needs --since", err)
        self.assertEqual(self.segments(), [])

    def test_a_rejection_written_during_the_judgment_wins(self):
        hand = {
            "ts": "2026-11-14T05:10:00Z",
            "ref": "r:1",
            "digest": D1,
            "state": "rejected",
            "reason": "by hand",
        }
        key = (
            "results/fixture-redistribution/20261114T051000000000Z-none-00000000.jsonl"
        )
        self.fake.objects[key] = (dumps(hand, "fixture-redistribution") + "\n").encode()
        sound = {**hand, "ts": "2026-11-14T05:20:00Z", "state": "sound", "run": "R"}
        lines = [sound, {**sound, "digest": D2}]
        code, err = run_err(
            "record", "--policy", self.POLICY_FILE, "--results", self.URL,
            "--run", "R", "--since", "20261114T050000Z",
            "--lines", self.write("l.json", lines),
        )  # fmt: skip
        self.assertEqual(code, 1)
        stored = journal.open_store(self.URL).read("fixture-redistribution")
        self.assertEqual({x["digest"] for x in stored}, {D1, D2})  # the hand's, the new
        self.assertIn(f"fixture-redistribution: {D1}: rejected (by hand)", err)
        self.assertNotIn(f"{D2}:", err)

    def test_a_start_that_is_not_a_date_writes_nothing(self):
        verdict = self.classify(LIGHT, "r:1", D1, report("Direct placement"))
        code, err = run_err(
            "record", "--policy", self.POLICY_FILE, "--results", self.URL,
            "--run", "R", "--since", "not-a-date",
            "--lines", self.write("l.json", [verdict]),
        )  # fmt: skip
        self.assertEqual(code, 1)
        self.assertIn("--since must be %Y%m%dT%H%M%SZ, got 'not-a-date'", err)
        self.assertEqual(self.segments(), [])

    def test_two_steps_of_the_same_run_never_conflict(self):
        base = (
            "--policy", self.POLICY_FILE, "--results", self.URL,
            "--run", "R", "--since", "20201114T050000Z",
        )  # fmt: skip
        verdict = {
            **self.classify(LIGHT, "r:1", D1, report("Direct placement")),
            "run": "R",
        }
        placed = {**verdict, "state": "placement"}  # the same digest, the same run
        self.assertEqual(
            run_err("record", *base, "--lines", self.write("a.json", [verdict])),
            (0, ""),
        )
        self.assertEqual(
            run_err("record", *base, "--lines", self.write("b.json", [placed])),
            (0, ""),
        )
        self.assertEqual(len(self.segments()), 2)


class Import(Workdir):
    """`uske import`: hand-written journal lines enter the journal as one segment per policy."""

    NOW = "2026-10-10T10:00:00Z"
    NAME = "a-4711-redis-7"

    def setUp(self):
        super().setUp()
        patcher = mock.patch.object(cli, "_now", return_value=self.NOW)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.results = str(self.tmp / "results")

    def do_import(self, policies: Path = ROOT / "policies", results: str | None = None):
        return run(
            "import", "--policies", str(policies),
            "--results", results or self.results, "--run", "R",
        )  # fmt: skip

    def test_a_closure_approved_during_a_screening_enters_the_journal(self):
        origin = [json.loads(t) for t in JOURNAL.read_text().splitlines()]
        closure = origin[1]
        # the screening judged the digest again after the closure was written
        screening = {
            **closure, "state": "rejected", "ts": "2026-09-22T09:10:00Z", "run": "S",
        }  # fmt: skip
        screening.pop("arbitration")
        journal.open_store(self.results).append(
            self.NAME, [screening], envelope=envelope(self.NAME)
        )
        code, out = self.do_import()
        self.assertEqual(code, 0)
        self.assertEqual(out, [{"policy": self.NAME, "imported": 5}])
        lines = journal.open_store(self.results).read(self.NAME)
        last = [x for x in lines if x["digest"] == closure["digest"]][-1]
        self.assertEqual(last["state"], "abandoned")
        self.assertEqual(last["ts"], self.NOW)
        self.assertEqual(last["ts_origin"], closure["ts"])
        self.assertEqual(last["run"], "R")
        self.assertEqual(last["arbitration"]["by"], "cao-data")
        # replaying never re-dates an older line over it
        self.assertEqual(self.do_import()[1], [{"policy": self.NAME, "imported": 0}])
        lines = journal.open_store(self.results).read(self.NAME)
        self.assertEqual(
            [x for x in lines if x["digest"] == closure["digest"]][-1]["state"],
            "abandoned",
        )

    def test_a_repeated_state_is_recorded_once_and_never_replayed(self):
        origin = [json.loads(t) for t in JOURNAL.read_text().splitlines()]
        first = origin[0]  # rejected 09-14
        earlier = {**first, "ts": "2026-09-01T00:00:00Z"}
        journal.open_store(self.results).append(
            self.NAME, [earlier], envelope=envelope(self.NAME)
        )
        self.assertEqual(self.do_import()[1][0]["imported"], 5)
        placed = {**first, "state": "direct-placement", "ts": "2026-11-01T00:00:00Z"}
        journal.open_store(self.results).append(
            self.NAME, [placed], envelope=envelope(self.NAME)
        )
        self.assertEqual(self.do_import()[1][0]["imported"], 0)
        lines = journal.open_store(self.results).read(self.NAME)
        mine = [x for x in lines if x["digest"] == first["digest"]]
        self.assertEqual(mine[-1]["state"], "direct-placement")

    def test_importing_twice_adds_nothing(self):
        self.do_import()
        before = Path(self.results, f"{self.NAME}.jsonl").read_text()
        self.assertEqual(self.do_import()[1], [{"policy": self.NAME, "imported": 0}])
        self.assertEqual(Path(self.results, f"{self.NAME}.jsonl").read_text(), before)

    def test_lines_already_in_the_journal_under_their_own_ts_are_not_imported(self):
        origin = [json.loads(t) for t in JOURNAL.read_text().splitlines()]
        later = {**origin[0], "state": "placed", "ts": "2026-10-01T00:00:00Z"}
        later.pop("report")
        migrated = sorted([*origin, later], key=lambda x: x["ts"])
        journal.open_store(self.results).append(
            self.NAME, migrated, envelope=envelope(self.NAME)
        )
        self.assertEqual(self.do_import()[1], [{"policy": self.NAME, "imported": 0}])
        lines = journal.open_store(self.results).read(self.NAME)
        self.assertEqual(len(lines), 6)
        mine = [x for x in lines if x["digest"] == origin[0]["digest"]]
        self.assertEqual(mine[-1]["state"], "placed")

    def test_an_invalid_line_writes_nothing_and_names_file_and_line(self):
        repo = self.tmp / "policies"
        shutil.copytree(ROOT / "policies", repo)
        bad = repo / "projets" / "a-4711" / "redis-7.journal.jsonl"
        good = JOURNAL.read_text().splitlines()
        for broken, line in (
            ("{not json", 2),
            (json.dumps({"digest": D1, "state": "x"}), 2),
            (json.dumps({**json.loads(good[1]), "state": "quarantine"}), 2),
        ):
            bad.write_text("\n".join([good[0], broken]) + "\n")
            code, err = run_err(
                "import",
                "--policies",
                str(repo),
                "--results",
                self.results,
                "--run",
                "R",
            )
            self.assertEqual(code, 1)
            self.assertIn(f"redis-7.journal.jsonl:{line}", err)
            self.assertFalse(Path(self.results).exists())
        self.assertIn("'quarantine' is now named 'rejected'", err)  # the last one

    def test_an_exception_says_who_decided_and_why(self):
        repo = self.tmp / "policies"
        shutil.copytree(ROOT / "policies", repo)
        file = repo / "projets" / "a-4711" / "redis-7.journal.jsonl"
        exception = json.loads(JOURNAL.read_text().splitlines()[4])
        who, why = "arbitration.by (who decided)", "arbitration.reason (why)"
        for arbitration, missing in (
            (None, f"{who} and {why}"),
            ({"reason": "r"}, who),
            ({"by": " ", "reason": "r"}, who),
            ({"by": "cao"}, why),
            ({"by": "cao", "reason": 3}, why),
        ):
            with self.subTest(arbitration=arbitration):
                line = {**exception, "arbitration": arbitration}
                if arbitration is None:
                    del line["arbitration"]
                file.write_text(json.dumps(line) + "\n")
                code, err = run_err(
                    "import", "--policies", str(repo),
                    "--results", self.results, "--run", "R",
                )  # fmt: skip
                self.assertEqual(code, 1)
                self.assertIn(
                    f"redis-7.journal.jsonl:1: placed-by-exception needs {missing}\n",
                    err,
                )
                self.assertFalse(Path(self.results).exists())

    def test_a_state_outside_the_outcomes_is_not_an_error(self):
        self.assertEqual(self.do_import()[0], 0)  # the fixture carries `abandoned`

    def test_a_policy_without_a_journal_file_is_skipped(self):
        found = self.tmp / "policies"
        found.mkdir()
        shutil.copy(ROOT / "policies" / "projets" / "a-4711" / "redis-7.yaml", found)
        self.assertEqual(self.do_import(found), (0, []))

    def test_on_s3_each_policy_gets_one_segment(self):
        fake = FakeS3()
        real = journal.S3Store
        patcher = mock.patch.object(
            journal, "S3Store", lambda url: real(url, client=fake)
        )
        patcher.start()
        self.addCleanup(patcher.stop)
        out = self.do_import(results="s3://uske/results")[1]
        self.assertEqual(out, [{"policy": self.NAME, "imported": 5}])
        self.assertEqual(len([k for k in fake.objects if k.endswith(".jsonl")]), 1)
        self.assertEqual(
            self.do_import(results="s3://uske/results")[1][0]["imported"], 0
        )


class FromResults(Workdir):
    """`uske import --from-results`: the volume's journal and reports move to S3, and back."""

    URL = "s3://uske/results"

    def setUp(self):
        super().setUp()
        self.fake = FakeS3()
        real = journal.S3Store
        patcher = mock.patch.object(
            journal, "S3Store", lambda url: real(url, client=self.fake)
        )
        patcher.start()
        self.addCleanup(patcher.stop)
        self.volume = self.tmp / "volume"
        (self.volume / "reports" / "p" / "sha256-a").mkdir(parents=True)
        (self.volume / "reports" / "p" / "sha256-a" / "r.html").write_text("<html>")
        (self.volume / "reports" / "p" / "sha256-a" / "r.json").write_text("{}")
        self.lines = [
            {"digest": "sha256:a", "state": "rejected", "ts": "2026-09-01T00:00:00Z",
             "run": "old-1", "report": "reports/p/sha256-a/r.html"},
            {"digest": "sha256:a", "state": "direct-placement", "ts": "2026-09-02T00:00:00Z",
             "run": "old-2", "report": "reports/p/sha256-a/r.json", "extra": "é"},
            {"digest": "sha256:b", "state": "rejected", "ts": "2026-09-03T00:00:00Z"},
        ]  # fmt: skip
        (self.volume / "p.jsonl").write_text(
            "".join(dumps(x) + "\n" for x in self.lines)
        )
        (self.volume / "q.jsonl").write_text("")
        (self.volume / "reports" / "link").symlink_to(self.volume / "p.jsonl")

    def migrate(self, source, dest):
        return run("import", "--from-results", source, "--results", dest)

    def test_the_volume_moves_to_the_prefix_and_a_rerun_writes_nothing(self):
        code, out = self.migrate(str(self.volume), self.URL)
        self.assertEqual(code, 0)
        self.assertEqual(
            out,
            [
                {"policy": "p", "imported": 3},
                {"policy": "q", "imported": 0},
                {"reports": 2},
            ],
        )
        segments = [k for k in self.fake.objects if k.endswith(".jsonl")]
        self.assertEqual(len(segments), 1)
        got = journal.open_store(self.URL).read("p")
        self.assertEqual(got, self.lines)
        self.assertEqual(
            self.fake.objects["results/reports/p/sha256-a/r.html"], b"<html>"
        )
        self.assertNotIn("results/reports/link", self.fake.objects)
        before = dict(self.fake.objects)
        self.assertEqual(
            self.migrate(str(self.volume), self.URL)[1],
            [{"policy": "p", "imported": 0}, {"policy": "q", "imported": 0}, {"reports": 0}],
        )  # fmt: skip
        self.assertEqual(self.fake.objects, before)

    def test_the_way_back_gives_one_file_per_policy(self):
        self.migrate(str(self.volume), self.URL)
        back = str(self.tmp / "back")
        code, out = self.migrate(self.URL, back)
        self.assertEqual(code, 0)
        self.assertEqual(out, [{"policy": "p", "imported": 3}, {"reports": 2}])
        self.assertEqual(
            sorted(p.name for p in Path(back).glob("*.jsonl")), ["p.jsonl"]
        )
        self.assertEqual(
            [x["digest"] for x in results.read(Path(back, "p.jsonl"))],
            ["sha256:a", "sha256:a", "sha256:b"],
        )
        self.assertEqual(Path(back, "reports/p/sha256-a/r.html").read_text(), "<html>")
        self.assertEqual(self.migrate(self.URL, back)[1][0]["imported"], 0)

    def test_a_line_missing_from_the_destination_is_added_alone(self):
        journal.open_store(self.URL).append("p", self.lines[:1], envelope=envelope())
        self.assertEqual(self.migrate(str(self.volume), self.URL)[1][0]["imported"], 2)
        self.assertEqual(len(journal.open_store(self.URL).read("p")), 3)

    def test_the_way_back_onto_the_same_volume_adds_nothing(self):
        self.migrate(str(self.volume), self.URL)
        before = (self.volume / "p.jsonl").read_bytes()
        out = self.migrate(self.URL, str(self.volume))[1]
        self.assertEqual(out[0], {"policy": "p", "imported": 0})
        self.assertEqual((self.volume / "p.jsonl").read_bytes(), before)

    def test_a_malformed_line_is_an_error_not_a_traceback(self):
        (self.volume / "bad.jsonl").write_text("{nope\n")
        code, err = run_err(
            "import", "--from-results", str(self.volume), "--results", self.URL
        )
        self.assertEqual(code, 1)
        self.assertIn("error: bad:", err)
        self.assertEqual(self.fake.objects, {})

    def test_a_folder_marker_is_not_a_report(self):
        self.fake.objects["results/reports/p/"] = b""
        self.assertEqual(journal.open_store(self.URL).report_keys(), [])

    def test_policies_and_from_results_exclude_each_other(self):
        code, _ = run("import", "--from-results", str(self.volume), "--policies", "x",
                      "--results", self.URL)  # fmt: skip
        self.assertEqual(code, 1)

    def test_without_from_results_policies_and_run_are_still_needed(self):
        self.assertEqual(run("import", "--results", self.URL)[0], 1)
