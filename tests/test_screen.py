"""`uske screen`, driven against fake `regis` and `knock` (tests/fakes) that write frozen files.

Each test names the scenario of `specs/screen-command/spec.md` (change
`screen-and-policy-fan-out`) it makes true.
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import shlex
import shutil
import stat
import subprocess
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path
from unittest import mock

from tests.envelope import dumps
from uske import cli, journal, policies, results, screen

HERE = Path(__file__).parent
FAKES = HERE / "fakes"
FIXTURES = HERE / "fixtures" / "policies"
PLAYBOOKS = HERE / "fixtures" / "repo" / "playbooks"
STANDARD = FIXTURES / "standard.yaml"
REDISTRIBUTION = FIXTURES / "redistribution.yaml"
UNKNOWN = FIXTURES / "unknown.yaml"

D1, D2, D3, D4, D5 = ("sha256:" + c * 64 for c in "12345")
EPOCH = "20261017T040000Z"


def held(source: str, transform_version: str = "") -> str:
    """The digest the fake knock gives the image it repairs (or only transforms) from `source`."""
    seed = f"held:{source}" + (f":{transform_version}" if transform_version else "")
    return "sha256:" + hashlib.sha256(seed.encode()).hexdigest()


def placed(source: str) -> str:
    return "sha256:" + hashlib.sha256(f"placed:{source}".encode()).hexdigest()


def without_ts(lines: list[dict]) -> list[dict]:
    return [{k: v for k, v in line.items() if k != "ts"} for line in lines]


# the placer with the key of the re-judgments: another command than the one that admits
SIGNER = "env KNOCK_ATTEST_KEY_REF=verdict.key knock"


class Fakes(unittest.TestCase):
    """A temporary directory, the fakes first on PATH, and their calls logged."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(
            self._tmp.cleanup
        )  # last: other cleanups may need the directory
        self.tmp = Path(self._tmp.name)
        self.results = self.tmp / "results"
        self.work = self.tmp / "work"
        self.calls_file = self.tmp / "calls.log"
        self.env = {
            "PATH": f"{FAKES}{os.pathsep}{os.environ['PATH']}",
            "FAKE_CALLS": str(self.calls_file),
            "FAKE_VERDICTS": "{}",
            "FAKE_FAIL": "",
        }
        for name in ("USKE_REGIS_CMD", "USKE_KNOCK_CMD", "USKE_AFTER_RECORD"):
            self.env[name] = ""
        self.env["USKE_KNOCK_SIGN_CMD"] = SIGNER
        patcher = mock.patch.dict(os.environ, self.env)
        patcher.start()
        self.addCleanup(patcher.stop)

    def verdicts(self, **by_digest: str) -> None:
        os.environ["FAKE_VERDICTS"] = json.dumps(by_digest)

    def screen(self, *argv: str) -> tuple[int, list[dict], str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(
                [
                    "screen",
                    "--results",
                    str(self.results),
                    "--work",
                    str(self.work),
                    "--playbooks",
                    str(PLAYBOOKS),
                    "--epoch",
                    EPOCH,
                    *argv,
                ]
            )
        lines = [json.loads(line) for line in out.getvalue().splitlines() if line]
        return code, lines, err.getvalue()

    def calls(self) -> list[str]:
        if not self.calls_file.exists():
            return []
        return self.calls_file.read_text().splitlines()

    def journal(self, name: str) -> list[dict]:
        path = self.results / f"{name}.jsonl"
        if not path.exists():
            return []
        return results.read(path)


def step(*argv: str) -> object:
    """One workflow step, as the `uske` template runs it."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main(list(argv))
    assert code == 0, (argv, err.getvalue())
    text = out.getvalue().strip()
    return json.loads(text) if text else None


def tool(*argv: str) -> int:
    """`regis` or `knock`, as their templates run them."""
    return subprocess.run(list(argv), check=False, capture_output=True).returncode


class Parity(Fakes):
    """*The same lines as the steps*."""

    playbooks = PLAYBOOKS

    def steps(self, policy_file: Path, results: Path, work: Path, run: str) -> None:
        """The `policy` template of deploy/base/workflowtemplate.yaml, step by step."""
        self.gates(policy_file, results, work, run)
        self.replay(policy_file, results, work, run)

    def replay(self, policy_file: Path, results: Path, work: Path, run: str) -> None:
        """From `replay-plan` on."""
        name = policies.load(policy_file).name
        policy = ("--policy", str(policy_file))
        kept = ("--results", str(results))
        rules = ("--playbooks", str(self.playbooks))
        # the run's start: an earlier run's lines are not late ones
        since = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        written = ("--run", run, "--since", since)
        directory, verdicts = work / "replay" / name, work / "verdicts" / f"{name}.json"
        signed = verdicts.with_suffix(".signed.json")
        # replay-plan
        owed = step("replay-plan", *policy, *rules, *kept, "--out", str(directory))
        if owed["replay"] + owed["missing"]:
            # replay, replay-record
            playbook = step("resolve", *policy, *rules)["playbook"]
            for report in directory.glob("*/kept.json"):
                tool(
                    "regis", "evaluate", str(report), "--playbook", playbook,
                    "-D", str(report.parent), "-o", "report.{format}", "--html",
                )  # fmt: skip
            step(
                "replay-record", *policy, *rules, *kept, "--replay", str(directory),
                *written,
            )  # fmt: skip
        elif not owed["due"]:
            return
        # verdicts, sign, record
        if step("verdicts", *policy, *kept, "--out", str(verdicts))["due"]:
            tool(
                "knock", "sign-verdicts",
                "--rejudgments", str(verdicts), "--out", str(signed),
            )  # fmt: skip
            step("record", *policy, *kept, *written, "--signed", str(signed))

    def gates(self, policy_file: Path, results: Path, work: Path, run: str) -> None:
        path = str(policy_file)
        name = policies.load(policy_file).name
        directory = work / "policies" / name
        for d in ("plans", "staged", "applied", "approve-lines"):
            (work / d).mkdir(parents=True, exist_ok=True)
        plan, approved = (
            work / "plans" / f"{name}.json",
            work / "plans" / f"{name}.approved.json",
        )
        staged = work / "staged" / f"{name}.json"
        staged_approved = work / "staged" / f"{name}.approved.json"
        applied = work / "applied" / f"{name}.json"
        approve_lines = work / "approve-lines" / f"{name}.json"
        judged = work / "judged"  # the reports the classify steps hand record
        # prepare
        step("prepare", "--policy", path, "--out", str(directory / "policy.yaml"))
        # plan
        tool("knock", "reconcile", str(directory), "--plan-out", str(plan))
        # pending, resolve
        todo = step(
            "pending",
            "--playbooks",
            str(self.playbooks),
            "--policy",
            path,
            "--plan",
            str(plan),
            "--results",
            str(results),
        )
        resolved = step("resolve", "--policy", path, "--playbooks", str(self.playbooks))

        def evaluate(item: dict, lines: str) -> None:
            out = work / lines / name / f"{item['key']}.json"
            out.parent.mkdir(parents=True, exist_ok=True)
            if resolved["playbook"] is None:  # unevaluated
                value = step(
                    "classify",
                    "--ref",
                    item["ref"],
                    "--digest",
                    item["digest"],
                    "--run",
                    run,
                )
            else:  # evaluate: regis-analyze, then classify
                reports = work / "reports" / item["key"]
                code = tool(
                    "regis", "analyze", item["target"], "--playbook", resolved["playbook"],
                    "-D", str(reports), "-o", "report.{format}", "--html", "--markdown",
                )  # fmt: skip
                value = step(
                    "classify", "--playbook", resolved["playbook"],
                    "--ref", item["ref"], "--digest", item["digest"],
                    "--report", str(reports / "report.json"),
                    "--keep-reports", str(judged), "--policy", path,
                    "--regis-exit", str(code),
                    "--source-ref", item.get("sourceRef", ""),
                    "--source-digest", item.get("source", ""),
                    "--epoch", item.get("epoch", ""), "--run", run,
                )  # fmt: skip
            out.write_text(json.dumps(value))

        for item in todo:
            evaluate(item, "lines")
        # record
        record = ("record", "--policy", path, "--results", str(results))
        step(*record, "--lines", str(work / "lines" / name), "--reports", str(judged))
        # approve
        count = step(
            "approve", "--policy", path, "--results", str(results), "--plan", str(plan),
            "--out", str(approved), "--transit", "transit", "--epoch", EPOCH,
            "--lines-out", str(approve_lines), "--run", run,
        )  # fmt: skip
        # record-approve
        step(*record, "--lines", str(approve_lines))
        if count["approved"] == 0:
            return
        # place, place-staged
        stage = (
            ["--stage-to", "transit", "--staged-out", str(staged)]
            if count["ordered"]
            else []
        )
        tool(
            "knock", "reconcile", str(directory), "--apply-plan", str(approved), *stage,
            "--applied-out", str(applied),
        )  # fmt: skip
        # record-applied
        step(
            *record,
            "--applied",
            str(applied),
            "--run",
            run,
            "--since",
            "20200101T000000Z",
        )
        if not count["ordered"]:
            return
        # second-gate: pending, evaluate, record, approve, promote, record-promoted
        held_items = step(
            "pending",
            "--playbooks",
            str(self.playbooks),
            "--policy",
            path,
            "--staged",
            str(staged),
            "--results",
            str(results),
        )
        for item in held_items:
            evaluate(item, "staged-lines")
        step(
            *record,
            "--lines",
            str(work / "staged-lines" / name),
            "--reports",
            str(judged),
        )
        promoted = step(
            "approve", "--policy", path, "--results", str(results),
            "--staged", str(staged), "--out", str(staged_approved),
            "--lines-out", str(work / "staged-approve-lines" / name), "--run", run,
        )  # fmt: skip
        if promoted["approved"]:
            tool("knock", "promote", str(directory), "--staged", str(staged_approved))
            step(
                *record,
                "--promoted",
                str(staged_approved),
                "--run",
                run,
                "--since",
                "20200101T000000Z",
            )

    def test_parity_screen_writes_the_lines_of_the_steps(self):
        # a copy, a source to repair whose repair is sound, a rejection; then an unknown track
        self.verdicts(**{D1: "direct", D2: "repairable", D3: "rejected", "*": "direct"})
        for policy_file in (STANDARD, UNKNOWN):
            name = policies.load(policy_file).name
            with self.subTest(policy=name):
                steps_results = self.tmp / f"steps-{name}"
                self.steps(
                    policy_file, steps_results, self.tmp / f"steps-work-{name}", "41"
                )
                code, _, _ = self.screen(
                    "--policy", str(policy_file), "--transit", "transit", "--run", "41"
                )
                self.assertEqual(code, 0)
                by_steps = results.read(steps_results / f"{name}.jsonl")
                self.assertEqual(
                    without_ts(self.journal(name)),
                    without_ts(by_steps),
                )
        self.assertEqual(len(self.journal("fixture-standard")), 6)

    def test_parity_holds_for_a_replayed_playbook(self):
        self.verdicts(**{D1: "direct", D2: "repairable", D3: "rejected", "*": "direct"})
        name = "fixture-standard"
        self.playbooks = self.tmp / "playbooks"
        shutil.copytree(PLAYBOOKS, self.playbooks)
        by_steps, work = self.tmp / "steps", self.tmp / "steps-work"
        screen = (
            "--policy", str(STANDARD), "--transit", "transit",
            "--playbooks", str(self.playbooks),
        )  # fmt: skip
        self.steps(STANDARD, by_steps, work, "41")
        self.assertEqual(self.screen(*screen, "--run", "41")[0], 0)
        os.environ["FAKE_PLANS"] = str(self.tmp / "none")  # all placed
        with (self.playbooks / "standard.yaml").open("a") as out:
            out.write("# changed\n")
        self.verdicts(**{D1: "rejected", "*": "direct"})
        self.steps(STANDARD, by_steps, work, "42")
        self.assertEqual(self.screen(*screen, "--run", "42")[0], 0)
        lines = self.journal(name)
        self.assertEqual(
            without_ts(lines), without_ts(results.read(by_steps / f"{name}.jsonl"))
        )
        self.assertEqual(len([x for x in lines if x.get("signed")]), 2)


class Copy(Fakes):
    def test_a_sound_copy_is_recorded_then_placed(self):
        """*Une copie saine*."""
        code, out, _ = self.screen("--policy", str(REDISTRIBUTION))
        self.assertEqual(code, 0)
        journal = self.journal("fixture-redistribution")
        self.assertEqual(
            [(line["digest"], line["state"], line.get("placed")) for line in journal],
            [(D4, "direct-placement", None), (D4, "direct-placement", placed(D4))],
        )
        applies = [c for c in self.calls() if "--apply-plan" in c]
        self.assertEqual(len(applies), 1)
        self.assertTrue(applies[0].startswith("knock reconcile "))
        self.assertNotIn("--stage-to", applies[0])
        approved = json.loads(Path(shlex.split(applies[0])[4]).read_text())
        self.assertEqual([op["sourceDigest"] for op in approved["operations"]], [D4])
        self.assertEqual(
            out,
            [
                {
                    "policy": "fixture-redistribution",
                    "judged": 1,
                    "approved": 1,
                    "ordered": 0,
                    "promoted": 0,
                    "replayed": 0,
                    "signed": 0,
                    "outcome": "ok",
                }
            ],
        )

    def test_a_rejection_is_a_business_outcome(self):
        """*A rejection*."""
        self.verdicts(**{"*": "rejected"})
        code, out, _ = self.screen("--policy", str(REDISTRIBUTION))
        self.assertEqual(code, 0)
        self.assertEqual(
            [line["state"] for line in self.journal("fixture-redistribution")],
            ["rejected"],
        )
        self.assertEqual((out[0]["approved"], out[0]["outcome"]), (0, "ok"))
        self.assertFalse([c for c in self.calls() if "--apply-plan" in c])

    def test_a_failed_judge_is_inconclusive_not_a_failure(self):
        self.verdicts(**{"*": "fail"})
        code, _, _ = self.screen("--policy", str(REDISTRIBUTION))
        self.assertEqual(code, 0)
        line = self.journal("fixture-redistribution")[0]
        self.assertEqual(line["state"], "inconclusive")
        self.assertNotIn("report", line)

    def test_a_policy_with_nothing_owed_records_nothing(self):
        os.environ["FAKE_PLANS"] = str(self.tmp / "none")
        code, out, _ = self.screen("--policy", str(REDISTRIBUTION))
        self.assertEqual(
            (code, out[0]["judged"], self.journal("fixture-redistribution")), (0, 0, [])
        )


class Reports(Fakes):
    """Names and forms are covered in test_reports.py."""

    def test_the_report_is_kept_and_cited_relative_to_the_results(self):
        """*A report cited by a relative path*."""
        code, _, _ = self.screen("--policy", str(REDISTRIBUTION), "--run", "41")
        self.assertEqual(code, 0)
        judged = (self.work / "reports").rglob("report.json")
        name = hashlib.sha256(next(judged).read_bytes()).hexdigest()
        relative = f"reports/fixture-redistribution/{D4}/{name}.md"
        self.assertEqual(self.journal("fixture-redistribution")[0]["report"], relative)
        for ext in (".md", ".html", ".json"):
            self.assertTrue((self.results / relative).with_suffix(ext).is_file())


class JudgeOnly(Fakes):
    def test_judge_only_prints_the_verdicts_and_places_nothing(self):
        """*Une demande de fusion*."""
        os.environ["USKE_AFTER_RECORD"] = f'touch "{self.tmp}/hooked"'
        code, out, _ = self.screen("--policy", str(REDISTRIBUTION), "--judge-only")
        self.assertEqual(code, 0)
        self.assertEqual(
            [(line["digest"], line["state"]) for line in out],
            [(D4, "direct-placement")],
        )
        self.assertTrue(out[0]["report"].startswith(str(self.work)))
        self.assertFalse(self.results.exists())
        self.assertFalse((self.tmp / "hooked").exists())
        knock = [c for c in self.calls() if c.startswith("knock")]
        self.assertEqual(len(knock), 1)
        self.assertIn("reconcile", knock[0])
        self.assertIn("--plan-out", knock[0])

    def test_judge_only_with_a_failed_plan_fails(self):
        os.environ["FAKE_FAIL"] = "plan"
        code, out, err = self.screen("--policy", str(REDISTRIBUTION), "--judge-only")
        self.assertEqual((code, out), (1, []))
        self.assertIn("--plan-out", err)


class UnknownRegime(Fakes):
    def test_an_unknown_track_is_never_judged(self):
        """*An unknown track*."""
        code, _, _ = self.screen("--policy", str(UNKNOWN))
        self.assertEqual(code, 0)
        self.assertFalse([c for c in self.calls() if c.startswith("regis")])
        self.assertEqual(
            [
                (line["digest"], line["state"], line["reason"])
                for line in self.journal("fixture-unknown")
            ],
            [(D5, "inconclusive", "uske/unknown-track")],
        )


def only_a_source_to_repair(tmp: Path) -> None:
    """fixture-standard's plan reduced to 1.1, D2: a source to repair."""
    os.environ["FAKE_PLANS"] = str(tmp / "plans")
    (tmp / "plans").mkdir()
    plan = json.loads((HERE / "fixtures/fakes/plans/fixture-standard.json").read_text())
    plan["operations"] = plan["operations"][1:2]
    (tmp / "plans/fixture-standard.json").write_text(json.dumps(plan))


class Repair(Fakes):
    def setUp(self) -> None:
        super().setUp()
        only_a_source_to_repair(self.tmp)

    def test_a_source_to_repair_is_held_judged_then_promoted(self):
        """*A source to repair*: promoted on direct-placement."""
        self.verdicts(**{D2: "repairable", held(D2): "direct"})
        code, out, _ = self.screen("--policy", str(STANDARD), "--transit", "transit")
        self.assertEqual(code, 0)
        calls = self.calls()
        apply = next(c for c in calls if "--apply-plan" in c)
        self.assertIn("--stage-to transit", apply)
        self.assertTrue(
            any(c.startswith("regis analyze") and held(D2) in c for c in calls)
        )
        self.assertTrue(any(c.startswith("knock promote") for c in calls))
        journal = self.journal("fixture-standard")
        self.assertEqual(journal[-1]["placed"], held(D2))
        self.assertEqual(journal[-1]["digest"], D2)
        self.assertEqual((out[0]["ordered"], out[0]["promoted"]), (1, 1))

    def test_a_held_image_whose_report_was_altered_is_not_promoted_and_judged_again(
        self,
    ):
        name = "fixture-standard"
        self.verdicts(**{D2: "repairable", held(D2): "direct"})
        forged = f"{self.results}/reports/{name}/{held(D2)}"
        os.environ["USKE_AFTER_RECORD"] = (
            f"[ $USKE_STEP != record-held ] || for r in {forged}/*.json; "
            'do echo "{}" > "$r"; done'
        )
        argv = ("--policy", str(STANDARD), "--transit", "transit")
        code, out, _ = self.screen(*argv)
        self.assertEqual((code, out[0]["promoted"]), (0, 0))
        self.assertFalse([c for c in self.calls() if c.startswith("knock promote")])
        self.assertEqual(
            [
                (
                    x["digest"],
                    x["state"],
                    x["reason"],
                    x.get("source"),
                    x.get("rebuilt"),
                )
                for x in self.journal(name)[-2:]
            ],
            [
                (held(D2), "inconclusive", "uske/report-altered", D2, None),
                (D2, "inconclusive", "uske/report-altered", None, held(D2)),
            ],
        )
        # the next screening judges it again, and the genuine report takes its place back
        os.environ["USKE_AFTER_RECORD"] = ""
        code, out, _ = self.screen(*argv)
        self.assertEqual((code, out[0]["promoted"]), (0, 1))
        self.assertEqual(self.journal(name)[-1]["placed"], held(D2))

    def test_a_refused_repair_is_never_promoted(self):
        """*A source to repair*: refused, not promoted, and the source closed."""
        self.verdicts(**{D2: "repairable", held(D2): "rejected"})
        code, out, _ = self.screen("--policy", str(STANDARD), "--transit", "transit")
        self.assertEqual(code, 0)
        self.assertFalse([c for c in self.calls() if c.startswith("knock promote")])
        self.assertEqual(
            self.journal("fixture-standard")[-1]["reason"], "uske/remediation-refused"
        )
        self.assertEqual(out[0]["promoted"], 0)

    def test_without_a_transit_nothing_is_ordered(self):
        self.verdicts(**{D2: "repairable"})
        code, _, err = self.screen("--policy", str(STANDARD))
        self.assertEqual(code, 0)
        self.assertIn("warning: fixture-standard: 1 source(s) to repair", err)
        self.assertIn("--transit", err)
        self.assertEqual(
            self.journal("fixture-standard")[-1]["reason"], "uske/no-transit"
        )
        self.assertFalse([c for c in self.calls() if "--apply-plan" in c])

    def test_a_failed_promotion_fails_the_policy_and_records_no_placement(self):
        self.verdicts(**{D2: "repairable", held(D2): "direct"})
        os.environ["FAKE_FAIL"] = "promote"
        code, out, err = self.screen("--policy", str(STANDARD), "--transit", "transit")
        self.assertEqual(
            (code, out[0]["outcome"], out[0]["promoted"]), (1, "failed", 0)
        )
        self.assertFalse(
            [line for line in self.journal("fixture-standard") if line.get("placed")]
        )
        self.assertIn("knock promote", err)

    def test_a_failed_apply_still_judges_and_promotes_what_was_held(self):
        self.verdicts(**{D2: "repairable", held(D2): "direct"})
        os.environ["FAKE_FAIL"] = "apply"
        code, out, _ = self.screen("--policy", str(STANDARD), "--transit", "transit")
        self.assertEqual(
            (code, out[0]["outcome"], out[0]["promoted"]), (1, "failed", 1)
        )
        self.assertTrue(any(c.startswith("knock promote") for c in self.calls()))


class Policies(Fakes):
    def test_a_policy_breaks_the_next_goes_through(self):
        """*Une politique casse, la suivante passe*."""
        os.environ["FAKE_FAIL"] = "apply:fixture-redistribution"
        code, out, err = self.screen("--policies", str(FIXTURES))
        self.assertEqual(code, 1)
        self.assertIn("skipped:", err)
        self.assertEqual(
            [(o["policy"], o["outcome"]) for o in out],
            [
                ("fixture-redistribution", "failed"),
                ("fixture-standard", "ok"),
                ("fixture-unknown", "ok"),
            ],
        )
        self.assertTrue(
            any("--apply-plan" in c and "fixture-standard" in c for c in self.calls())
        )
        self.assertIn("error: screening failed for: fixture-redistribution", err)

    def test_a_journal_error_fails_its_policy_only(self):
        append = journal.DirStore.append

        def broken(store, policy, lines, **kwargs):
            if policy == "fixture-redistribution":
                raise journal.JournalError("s3://uske: unreachable")
            return append(store, policy, lines, **kwargs)

        with mock.patch.object(journal.DirStore, "append", broken):
            code, out, err = self.screen("--policies", str(FIXTURES))
        self.assertEqual(code, 1)
        self.assertEqual(
            [(o["policy"], o["outcome"]) for o in out],
            [
                ("fixture-redistribution", "failed"),
                ("fixture-standard", "ok"),
                ("fixture-unknown", "ok"),
            ],
        )
        self.assertIn("error: fixture-redistribution: s3://uske: unreachable", err)
        self.assertFalse(
            [
                c
                for c in self.calls()
                if "--apply-plan" in c and "fixture-redistribution" in c
            ]
        )

    def test_a_failed_plan_fails_its_policy_only(self):
        os.environ["FAKE_FAIL"] = "plan:fixture-standard"
        code, out, _ = self.screen("--policies", str(FIXTURES))
        self.assertEqual(code, 1)
        self.assertEqual([o["outcome"] for o in out], ["ok", "failed", "ok"])

    def test_an_unreadable_policy_file_is_a_failure(self):
        code, out, err = self.screen("--policy", str(FIXTURES / "broken.yaml"))
        self.assertEqual((code, out), (1, []))
        self.assertIn("error:", err)

    def test_a_reused_work_directory_replays_nothing(self):
        self.screen("--policy", str(REDISTRIBUTION))
        stale = self.work / "lines" / "fixture-redistribution" / "stale.json"
        stale.write_text(
            json.dumps(
                {
                    "ts": "2099-01-01T00:00:00Z",
                    "ref": "x",
                    "digest": D1,
                    "state": "rejected",
                    "ruleset": "none",
                }
            )
        )
        code, out, _ = self.screen("--policy", str(REDISTRIBUTION))
        self.assertEqual((code, out[0]["judged"]), (0, 0))
        self.assertNotIn(
            D1, [line["digest"] for line in self.journal("fixture-redistribution")]
        )

    def test_without_work_a_kept_temporary_directory_is_named(self):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(
                ["screen", "--policy", str(REDISTRIBUTION), "--results", str(self.results),
                 "--playbooks", str(PLAYBOOKS), "--judge-only"]
            )  # fmt: skip
        self.assertEqual(code, 0)
        work = Path(
            next(
                line
                for line in err.getvalue().splitlines()
                if line.startswith("work: ")
            )[6:]
        )
        self.addCleanup(lambda: subprocess.run(["rm", "-rf", str(work)], check=False))
        self.assertTrue((work / "plans" / "fixture-redistribution.json").is_file())


class Names(Fakes):
    def write_policy(self, directory: Path, name: str) -> Path:
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / f"{len(list(directory.iterdir()))}.yaml"
        path.write_text(
            REDISTRIBUTION.read_text().replace("fixture-redistribution", name)
        )
        return path

    def test_a_name_that_is_a_path_is_refused(self):
        canary = self.tmp / "x"
        canary.mkdir()
        (canary / "keep").write_text("")
        policy = self.write_policy(self.tmp / "p", "../x")
        code, out, err = self.screen("--policy", str(policy))
        self.assertEqual((code, out), (1, []))
        self.assertIn("DNS-1123", err)
        code, out, err = self.screen("--policies", str(self.tmp / "p"))
        self.assertEqual((code, out), (0, []))
        self.assertIn("skipped:", err)
        self.assertTrue((canary / "keep").exists())

    def test_names_follow_the_dns_1123_subdomain_rule(self):
        for name, valid in [
            ("base.debian", True),
            ("a-4711-redis-7", True),
            ("x" * 63, True),
            ("x" * 64, False),
            ("../x", False),
            ("Upper", False),
            ("a;b", False),
            ("-a", False),
            ("a.", False),
        ]:
            with self.subTest(name=name):
                path = self.write_policy(self.tmp / "n", name)
                if valid:
                    self.assertEqual(policies.load(path).name, name)
                else:
                    with self.assertRaises(policies.PolicyError):
                        policies.load(path)

    def test_a_file_that_is_not_text_is_skipped(self):
        """A macOS `._x.yaml` (AppleDouble) next to the policies is reported, not a crash."""
        root = self.tmp / "d"
        self.write_policy(root, "kept")
        (root / "._kept.yaml").write_bytes(b"\x00\x05\x16\x07\xa3\xff")
        found, errors = policies.load_dir(root)
        self.assertEqual([p.name for p in found], ["kept"])
        self.assertEqual(len(errors), 1)
        self.assertIn("._kept.yaml", errors[0])

    def test_paths_never_leave_work_or_results_even_for_an_unchecked_name(self):
        """Belt and braces: a Policy built without `load` cannot escape either."""
        canary = self.tmp / "x"
        (canary / "keep").mkdir(parents=True)
        loaded = policies.load(REDISTRIBUTION)
        escaping = policies.Policy(
            "../../x", loaded.path, loaded.track, loaded.document
        )
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            summary = screen.screen_policy(
                escaping, self.work, self.results, PLAYBOOKS, None, EPOCH, "",
                screen.Tools.from_env(os.environ), None, False,
            )  # fmt: skip
        self.assertEqual(summary["outcome"], "failed")
        self.assertIn("outside", err.getvalue())
        self.assertTrue((canary / "keep").is_dir())
        self.assertEqual(self.calls(), [])

    def test_a_digest_that_is_a_path_is_refused(self):
        plans = self.tmp / "plans"
        plans.mkdir()
        plan = json.loads(
            (HERE / "fixtures/fakes/plans/fixture-redistribution.json").read_text()
        )
        plan["operations"][0]["sourceDigest"] = "sha256:../../../x"
        (plans / "fixture-redistribution.json").write_text(json.dumps(plan))
        os.environ["FAKE_PLANS"] = str(plans)
        code, out, err = self.screen("--policy", str(REDISTRIBUTION))
        self.assertEqual((code, out[0]["outcome"]), (1, "failed"))
        self.assertIn("outside", err)

    def test_a_dotted_name_with_nothing_owed_is_ok(self):
        """`lines/base.debian` missing is no line, not a missing file."""
        policy = self.write_policy(self.tmp / "p", "base.debian")
        code, out, _ = self.screen("--policy", str(policy))
        self.assertEqual((code, out[0]["outcome"], out[0]["judged"]), (0, "ok", 0))

    def test_a_malformed_plan_fails_its_policy_only(self):
        plans = self.tmp / "plans"
        plans.mkdir()
        plan = json.loads(
            (HERE / "fixtures/fakes/plans/fixture-redistribution.json").read_text()
        )
        del plan["operations"][0]["sourceDigest"]
        (plans / "fixture-redistribution.json").write_text(json.dumps(plan))
        (plans / "fixture-standard.json").write_text(
            (HERE / "fixtures/fakes/plans/fixture-standard.json").read_text()
        )
        os.environ["FAKE_PLANS"] = str(plans)
        two = self.tmp / "two"
        two.mkdir()
        (two / "a.yaml").write_text(REDISTRIBUTION.read_text())
        (two / "b.yaml").write_text(STANDARD.read_text())
        code, out, err = self.screen("--policies", str(two))
        self.assertEqual(code, 1)
        self.assertEqual(
            [(o["policy"], o["outcome"]) for o in out],
            [("fixture-redistribution", "failed"), ("fixture-standard", "ok")],
        )
        self.assertIn(
            "knock ReconcilePlan: operations.0.sourceDigest: Field required", err
        )


class Journal(Fakes):
    def test_an_unwritable_journal_stops_before_placement(self):
        """*The journal cannot be written*: the report lands, the journal does not."""
        reports = self.results / "reports" / "fixture-redistribution" / D4
        reports.mkdir(
            parents=True
        )  # writable: the first write that fails is the journal's
        self.results.chmod(stat.S_IRUSR | stat.S_IXUSR)
        self.addCleanup(self.results.chmod, stat.S_IRWXU)
        code, out, err = self.screen("--policy", str(REDISTRIBUTION))
        self.assertEqual((code, out[0]["outcome"]), (1, "failed"))
        self.assertTrue(list(reports.iterdir()))
        self.assertFalse([c for c in self.calls() if "--apply-plan" in c])
        self.assertIn("error: fixture-redistribution:", err)
        self.assertIn("fixture-redistribution.jsonl", err)


class LateLine(Fakes):
    def test_a_line_written_by_hand_after_the_start_stops_the_policy(self):
        """*A line written by another run since its start wins*: the others are
        written and the hook sees them, then no placement."""
        plans = self.tmp / "plans"
        plans.mkdir()
        plan = json.loads(
            (HERE / "fixtures/fakes/plans/fixture-redistribution.json").read_text()
        )
        plan["operations"].append({**plan["operations"][0], "sourceDigest": D5})
        (plans / "fixture-redistribution.json").write_text(json.dumps(plan))
        os.environ["FAKE_PLANS"] = str(plans)
        self.results.mkdir()
        hand = {
            "ts": "2026-11-14T05:10:00Z",
            "ref": "r:1",
            "digest": D4,
            "state": "inconclusive",
            "reason": "by hand",
        }  # open, so the digest is still owed a verdict
        (self.results / "fixture-redistribution.jsonl").write_text(
            dumps(hand, "fixture-redistribution") + "\n"
        )
        hook = self.tmp / "hook"
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            summary = screen.screen_policy(
                policies.load(REDISTRIBUTION), self.work, self.results, PLAYBOOKS,
                "transit", EPOCH, "41", screen.Tools.from_env(os.environ),
                f'echo "$USKE_STEP" >> "{hook}"', False, "2026-11-14T05:00:00Z",
            )  # fmt: skip
        self.assertEqual(summary["outcome"], "failed")
        self.assertIn(
            f"fixture-redistribution: {D4}: inconclusive (by hand)", err.getvalue()
        )
        self.assertFalse([c for c in self.calls() if "--apply-plan" in c])
        self.assertEqual(
            [d["digest"] for d in self.journal("fixture-redistribution")], [D4, D5]
        )
        self.assertEqual(hook.read_text().split(), ["record"])


class Hook(Fakes):
    def screen_policy(self, policy: policies.Policy) -> dict:
        with contextlib.redirect_stderr(io.StringIO()):
            return screen.screen_policy(
                policy,
                self.work,
                self.results,
                PLAYBOOKS,
                "transit",
                EPOCH,
                "",
                screen.Tools.from_env(os.environ),
                os.environ["USKE_AFTER_RECORD"],
                False,
            )

    def test_a_hook_failing_at_the_second_gate_stops_the_promotion(self):
        only_a_source_to_repair(self.tmp)
        self.verdicts(**{D2: "repairable", held(D2): "direct"})
        count = self.tmp / "count"
        # succeeds after the first gate's record, fails after the held image's
        os.environ["USKE_AFTER_RECORD"] = (
            f'n=$(cat "{count}" 2>/dev/null || echo 0); n=$((n+1)); '
            f'echo $n > "{count}"; [ $n -lt 2 ]'
        )
        code, out, _ = self.screen("--policy", str(STANDARD), "--transit", "transit")
        self.assertEqual((code, out[0]["outcome"]), (1, "failed"))
        self.assertEqual(count.read_text().strip(), "2")
        calls = self.calls()
        self.assertTrue(any("--apply-plan" in c for c in calls))
        self.assertTrue(
            any(c.startswith("regis analyze") and held(D2) in c for c in calls)
        )
        self.assertFalse([c for c in calls if c.startswith("knock promote")])

    def test_the_journal_is_committed_before_the_placement(self):
        """*Commiter le journal avant de placer*."""
        os.environ["USKE_AFTER_RECORD"] = (
            'echo "hook $USKE_POLICY $USKE_RESULTS" >> "$FAKE_CALLS"'
        )
        code, _, _ = self.screen("--policy", str(REDISTRIBUTION))
        self.assertEqual(code, 0)
        calls = self.calls()
        hook = calls.index(f"hook fixture-redistribution {self.results}")
        apply = next(i for i, c in enumerate(calls) if "--apply-plan" in c)
        self.assertLess(hook, apply)
        # after the verdicts, then after the placement line
        self.assertEqual(calls.count(f"hook fixture-redistribution {self.results}"), 2)
        self.assertTrue(calls[-1].startswith("hook"))

    def steps(self) -> list[str]:
        return (self.tmp / "steps").read_text().split()

    def test_the_hook_knows_the_step_that_wrote(self):
        """*The hook knows which step calls it*."""
        only_a_source_to_repair(self.tmp)
        self.verdicts(**{D2: "repairable", held(D2): "direct"})
        os.environ["USKE_AFTER_RECORD"] = f'echo "$USKE_STEP" >> "{self.tmp}/steps"'
        code, _, _ = self.screen("--policy", str(STANDARD), "--transit", "transit")
        self.assertEqual(code, 0)
        self.assertEqual(self.steps(), ["record", "record-held", "record-promoted"])

    def test_the_hook_after_a_source_left_without_transit(self):
        """*A source to repair without a transit*."""
        self.verdicts(**{D2: "repairable"})
        os.environ["USKE_AFTER_RECORD"] = f'echo "$USKE_STEP" >> "{self.tmp}/steps"'
        self.screen("--policy", str(STANDARD))
        self.assertEqual(self.steps()[:2], ["record", "record-approve"])

    def test_the_hook_after_a_placement(self):
        os.environ["USKE_AFTER_RECORD"] = f'echo "$USKE_STEP" >> "{self.tmp}/steps"'
        self.screen("--policy", str(REDISTRIBUTION))
        self.assertEqual(self.steps(), ["record", "record-applied"])

    def test_a_failing_hook_stops_the_placement(self):
        """*The hook fails*."""
        os.environ["USKE_AFTER_RECORD"] = "false"
        code, out, err = self.screen("--policy", str(REDISTRIBUTION))
        self.assertEqual((code, out[0]["outcome"]), (1, "failed"))
        self.assertFalse([c for c in self.calls() if "--apply-plan" in c])
        self.assertIn("exit 1: sh -c false", err)

    def test_the_policy_name_never_reaches_the_shell(self):
        # `policies.load` refuses such a name; the hook must not rely on it
        name = "a;touch pwned"
        loaded = policies.load(STANDARD)
        odd = policies.Policy(
            name,
            loaded.path,
            loaded.track,
            {**loaded.document, "metadata": {"name": name}},
        )
        plans = self.tmp / "plans"
        plans.mkdir()
        plan = json.loads(
            (HERE / "fixtures/fakes/plans/fixture-redistribution.json").read_text()
        )
        for op in plan["operations"]:
            op["policy"] = name
        (plans / f"{name}.json").write_text(json.dumps(plan))
        os.environ["FAKE_PLANS"] = str(plans)
        witness = self.tmp / "witness"
        os.environ["USKE_AFTER_RECORD"] = (
            f'true; printf %s "$USKE_POLICY" > "{witness}"'
        )
        cwd = os.getcwd()
        os.chdir(self.tmp)
        self.addCleanup(os.chdir, cwd)
        summary = self.screen_policy(odd)
        self.assertEqual(summary["outcome"], "ok")
        self.assertEqual(witness.read_text(), name)
        self.assertFalse((self.tmp / "pwned").exists())
        self.assertFalse(Path(cwd, "pwned").exists())


class Tools(Fakes):
    def test_a_docker_prefix_is_split_and_run_without_a_shell(self):
        """*A docker prefix*."""
        bin_dir = self.tmp / "bin"
        bin_dir.mkdir()
        docker = bin_dir / "docker"
        docker.write_text('#!/bin/sh\nprintf "docker %s\\n" "$*" >> "$FAKE_CALLS"\n')
        docker.chmod(0o755)
        os.environ["PATH"] = f"{bin_dir}{os.pathsep}{os.environ['PATH']}"
        os.environ["USKE_REGIS_CMD"] = "docker run --rm -v /w:/w regis:1"
        self.assertEqual(
            screen.Tools.from_env(os.environ).regis,
            ["docker", "run", "--rm", "-v", "/w:/w", "regis:1"],
        )
        code, _, _ = self.screen("--policy", str(REDISTRIBUTION))
        self.assertEqual(code, 0)
        judged = [c for c in self.calls() if c.startswith("docker")]
        self.assertEqual(len(judged), 1)
        self.assertTrue(
            judged[0].startswith(
                "docker run --rm -v /w:/w regis:1 analyze harbor.example/"
            )
        )
        # no report from that judge: inconclusive, never a failure
        self.assertEqual(
            self.journal("fixture-redistribution")[0]["state"], "inconclusive"
        )

    def test_a_missing_placer_fails_before_anything(self):
        """*Le placeur manque*."""
        bin_dir = self.tmp / "bin"
        bin_dir.mkdir()
        (bin_dir / "regis").symlink_to(FAKES / "regis")
        os.environ["PATH"] = str(bin_dir)
        code, out, err = self.screen("--policy", str(REDISTRIBUTION))
        self.assertEqual((code, out), (1, []))
        self.assertIn("error: knock", err)
        self.assertFalse(self.results.exists())
        self.assertEqual(self.calls(), [])

    def test_the_bare_names_are_the_default(self):
        tools = screen.Tools.from_env({"USKE_REGIS_CMD": "  "})
        self.assertEqual((tools.regis, tools.knock), (["regis"], ["knock"]))

    def test_a_tool_that_cannot_start_is_reported(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code = screen.launch([str(self.tmp)])  # a directory: found, not executable
        self.assertEqual(code, 127)
        self.assertIn("failed to start", err.getvalue())

    def test_the_help_names_the_three_variables(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), self.assertRaises(SystemExit):
            cli.main(["screen", "--help"])
        for name in ("USKE_REGIS_CMD", "USKE_KNOCK_CMD", "USKE_AFTER_RECORD"):
            self.assertIn(name, out.getvalue())

    def test_policies_and_policy_are_exclusive(self):
        with (
            contextlib.redirect_stderr(io.StringIO()),
            self.assertRaises(SystemExit) as raised,
        ):
            cli.main(["screen", "--results", "r", "--policy", "a", "--policies", "b"])
        self.assertEqual(raised.exception.code, 2)


if __name__ == "__main__":
    unittest.main()


def only_a_transformed_source(tmp: Path, version: str) -> None:
    """fixture-standard's plan reduced to 1.0, D1, rebuilt by a transform that alters behavior."""
    os.environ["FAKE_PLANS"] = str(tmp / "plans")
    (tmp / "plans").mkdir(exist_ok=True)
    plan = json.loads((HERE / "fixtures/fakes/plans/fixture-standard.json").read_text())
    plan["operations"] = [
        {
            **plan["operations"][0],
            "transformed": True,
            "staged": True,
            "transformVersion": version,
        }
    ]
    (tmp / "plans/fixture-standard.json").write_text(json.dumps(plan))


class Transformation(Fakes):
    """*Une transformation qui modifie le comportement* : held, judged, then promoted or withheld."""

    def apply_calls(self) -> list[str]:
        return [c for c in self.calls() if "--apply-plan" in c]

    def test_a_transformed_image_is_held_judged_then_promoted(self):
        only_a_transformed_source(self.tmp, "v1")
        self.verdicts(**{D1: "direct", held(D1, "v1"): "direct"})
        code, out, _ = self.screen("--policy", str(STANDARD), "--transit", "transit")
        self.assertEqual(code, 0)
        self.assertIn("--stage-to transit", self.apply_calls()[0])
        self.assertTrue(any(c.startswith("knock promote") for c in self.calls()))
        self.assertEqual(self.journal("fixture-standard")[-1]["placed"], held(D1, "v1"))
        self.assertEqual((out[0]["ordered"], out[0]["promoted"]), (0, 1))

    def test_without_a_transit_the_operation_is_withheld_not_the_plan(self):
        only_a_transformed_source(self.tmp, "v1")
        self.verdicts(**{D1: "direct"})
        code, out, _ = self.screen("--policy", str(STANDARD))
        self.assertEqual((code, out[0]["outcome"]), (0, "ok"))
        self.assertEqual(
            self.journal("fixture-standard")[-1]["reason"], "uske/no-transit"
        )
        self.assertEqual(self.apply_calls(), [])

    def test_a_refused_transform_is_withheld_until_its_version_changes(self):
        only_a_transformed_source(self.tmp, "v1")
        self.verdicts(
            **{D1: "direct", held(D1, "v1"): "rejected", held(D1, "v2"): "direct"}
        )
        self.assertEqual(
            self.screen("--policy", str(STANDARD), "--transit", "transit")[0], 0
        )
        closing = self.journal("fixture-standard")[-1]
        self.assertEqual(
            (closing["digest"], closing["reason"], closing["transform_version"]),
            (D1, "uske/transformation-refused", "v1"),
        )
        # same version: nothing built, nothing judged
        self.calls_file.unlink()
        self.assertEqual(
            self.screen("--policy", str(STANDARD), "--transit", "transit")[0], 0
        )
        self.assertEqual(self.apply_calls(), [])
        # the policy's transform fixed: built, judged and promoted
        shutil.rmtree(self.tmp / "plans")
        only_a_transformed_source(self.tmp, "v2")
        code, out, _ = self.screen("--policy", str(STANDARD), "--transit", "transit")
        self.assertEqual((code, out[0]["promoted"]), (0, 1))
        self.assertEqual(self.journal("fixture-standard")[-1]["placed"], held(D1, "v2"))

    def test_a_second_refused_version_is_recorded_and_not_built_again(self):
        self.verdicts(
            **{D1: "direct", held(D1, "v1"): "rejected", held(D1, "v2"): "rejected"}
        )
        for version in ("v1", "v2"):
            only_a_transformed_source(self.tmp, version)
            self.screen("--policy", str(STANDARD), "--transit", "transit")
            self.assertEqual(
                self.journal("fixture-standard")[-1]["transform_version"], version
            )
        for version in ("v2", "v1"):  # v1 again: still refused under this playbook
            with self.subTest(version=version):
                only_a_transformed_source(self.tmp, version)
                self.calls_file.unlink()
                self.screen("--policy", str(STANDARD), "--transit", "transit")
                self.assertEqual(self.apply_calls(), [])

    def test_two_variants_refused_in_one_screening_are_both_withheld(self):
        only_a_transformed_source(self.tmp, "v1")
        path = self.tmp / "plans/fixture-standard.json"
        plan = json.loads(path.read_text())
        plan["operations"].append(
            {**plan["operations"][0], "tag": "1.0-b", "transformVersion": "v2"}
        )
        path.write_text(json.dumps(plan))
        self.verdicts(
            **{D1: "direct", held(D1, "v1"): "rejected", held(D1, "v2"): "rejected"}
        )
        self.screen("--policy", str(STANDARD), "--transit", "transit")
        self.calls_file.unlink()
        self.screen("--policy", str(STANDARD), "--transit", "transit")
        self.assertEqual(self.apply_calls(), [])


class Changing(Fakes):
    """Playbooks the test may change."""

    def setUp(self) -> None:
        super().setUp()
        self.playbooks = self.tmp / "playbooks"
        shutil.copytree(PLAYBOOKS, self.playbooks)

    def change(self, track: str) -> str:
        """The track's playbook changes; its new fingerprint."""
        path = self.playbooks / f"{track}.yaml"
        path.write_text(path.read_text() + "# changed\n")
        return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()

    def judged(self, policy: Path) -> list[str]:
        """One screening; the digests it sent to regis."""
        self.calls_file.unlink(missing_ok=True)
        code, _, err = self.screen(
            "--policy", str(policy), "--transit", "transit",
            "--playbooks", str(self.playbooks),
        )  # fmt: skip
        self.assertEqual(code, 0, err)
        return [
            shlex.split(c)[2].rsplit("@", 1)[-1]
            for c in self.calls()
            if c.startswith("regis")
        ]


class PlaybookChanged(Changing):
    """*A decision taken under another playbook is taken again*."""

    def test_a_refused_source_is_judged_again_and_placed(self):
        self.verdicts(**{D4: "rejected"})
        self.assertEqual(self.judged(REDISTRIBUTION), [D4])
        self.assertEqual(self.judged(REDISTRIBUTION), [])  # same playbook: decided
        self.change("redistribution")
        self.verdicts(**{D4: "direct"})
        self.assertEqual(self.judged(REDISTRIBUTION), [D4])
        self.assertEqual(
            self.journal("fixture-redistribution")[-1]["placed"], placed(D4)
        )

    def test_another_tracks_playbook_reopens_nothing(self):
        self.verdicts(**{D4: "rejected"})
        self.judged(REDISTRIBUTION)
        self.change("standard")
        self.assertEqual(self.judged(REDISTRIBUTION), [])

    def test_a_policy_that_changes_track_is_judged_again(self):
        self.verdicts(**{D4: "rejected"})
        self.judged(REDISTRIBUTION)
        moved = self.tmp / "moved.yaml"
        moved.write_text(
            REDISTRIBUTION.read_text().replace(
                "admission-track: redistribution", "admission-track: standard"
            )
        )
        self.verdicts(**{D4: "direct"})
        self.assertEqual(self.judged(moved), [D4])
        self.assertEqual(
            self.journal("fixture-redistribution")[-1]["placed"], placed(D4)
        )

    def test_the_same_refusal_is_recorded_once_under_the_new_playbook(self):
        self.verdicts(**{D4: "rejected"})
        self.judged(REDISTRIBUTION)
        new = self.change("redistribution")
        self.assertEqual(self.judged(REDISTRIBUTION), [D4])
        first, second = self.journal("fixture-redistribution")
        self.assertEqual((first["state"], second["state"]), ("rejected", "rejected"))
        self.assertNotEqual(first["ruleset"], new)
        self.assertEqual(second["ruleset"], new)
        self.assertEqual(self.judged(REDISTRIBUTION), [])
        self.assertEqual(len(self.journal("fixture-redistribution")), 2)

    def test_a_planned_operation_is_never_placed_on_a_former_playbook(self):
        self.judged(REDISTRIBUTION)  # sound, placed; the fake knock plans it again
        self.change("redistribution")
        self.verdicts(**{D4: "rejected"})
        self.assertEqual(self.judged(REDISTRIBUTION), [D4])
        self.assertFalse([c for c in self.calls() if "--apply-plan" in c])

    def test_a_refused_remediation_is_ordered_once_more(self):
        only_a_source_to_repair(self.tmp)
        self.verdicts(**{D2: "repairable", held(D2): "rejected"})
        self.assertEqual(self.judged(STANDARD), [D2, held(D2)])
        self.assertEqual(self.judged(STANDARD), [])
        new = self.change("standard")
        self.assertEqual(self.judged(STANDARD), [D2, held(D2)])
        closing = self.journal("fixture-standard")[-1]
        self.assertEqual(
            (closing["digest"], closing["reason"], closing["ruleset"]),
            (D2, "uske/remediation-refused", new),
        )
        self.assertEqual(self.judged(STANDARD), [])  # closed again

    def test_a_refused_transform_is_judged_again_at_the_same_version(self):
        only_a_transformed_source(self.tmp, "v1")
        self.verdicts(**{D1: "direct", held(D1, "v1"): "rejected"})
        self.judged(STANDARD)
        self.assertEqual(self.judged(STANDARD), [])
        self.change("standard")
        self.verdicts(**{D1: "direct", held(D1, "v1"): "direct"})
        self.assertEqual(self.judged(STANDARD), [D1, held(D1, "v1")])
        self.assertEqual(self.journal("fixture-standard")[-1]["placed"], held(D1, "v1"))

    def test_a_decision_by_hand_is_not_reopened(self):
        name = "fixture-redistribution"
        decision = {"by": "jdoe", "why": "no longer used"}
        for state in ("abandoned", "placed-by-exception", "rejected"):
            with self.subTest(state=state):
                shutil.rmtree(self.results, ignore_errors=True)
                self.verdicts(**{D4: "rejected"})
                self.judged(REDISTRIBUTION)
                with (self.results / f"{name}.jsonl").open("a") as out:
                    out.write(
                        dumps(
                            {
                                **self.journal(name)[-1],
                                "state": state,
                                "arbitration": decision,
                            }
                        )
                        + "\n"
                    )
                self.change("redistribution")
                self.assertEqual(self.judged(REDISTRIBUTION), [])


class Placing(Changing):
    """One image placed, which knock then plans nothing for."""

    name = "fixture-redistribution"
    image = "harbor.example/shared-test/app"

    def place(self) -> None:
        """D4 judged sound and placed; knock then plans nothing for it."""
        self.judged(REDISTRIBUTION)
        os.environ["FAKE_PLANS"] = str(self.tmp / "none")

    def again(self, *argv: str) -> tuple[int, dict, str]:
        """One more screening: its code, its summary and its messages."""
        self.calls_file.unlink(missing_ok=True)
        code, [summary], err = self.screen(
            "--policy", str(REDISTRIBUTION), "--playbooks", str(self.playbooks), *argv
        )
        return code, summary, err

    def verbs(self) -> list[str]:
        return [" ".join(shlex.split(c)[:2]) for c in self.calls()]


class Replayed(Placing):
    """*A playbook change reaches the images already placed*."""

    def test_a_placed_image_gets_a_line_and_a_signed_verdict(self):
        self.place()
        new = self.change("redistribution")
        code, summary, _ = self.again()
        self.assertEqual(
            (code, summary["replayed"], summary["signed"], summary["judged"]),
            (0, 1, 1, 0),
        )
        self.assertNotIn("regis analyze", self.verbs())  # no image is scanned again
        decided, signed = self.journal(self.name)[-2:]
        self.assertEqual(
            (decided["digest"], decided["state"], decided["ruleset"]),
            (D4, "direct-placement", new),
        )
        self.assertTrue(decided["standing"])
        self.assertEqual(
            (signed["signed"], signed["destination"], signed["report"]),
            (placed(D4), self.image, decided["report"]),
        )

    def test_an_image_that_no_longer_passes_is_signed_failed(self):
        for name in ("rejected", "repairable"):
            with self.subTest(name):
                shutil.rmtree(self.results, ignore_errors=True)
                os.environ.pop("FAKE_PLANS", None)
                self.verdicts()
                self.place()
                self.change("redistribution")
                self.verdicts(**{D4: name})
                code, _, _ = self.again()
                self.assertEqual(code, 0)
                [entry] = json.loads(
                    (self.work / "verdicts" / f"{self.name}.json").read_text()
                )["entries"]
                self.assertEqual(
                    (entry["destination"], entry["digest"], entry["result"]),
                    (self.image, placed(D4), "FAILED"),
                )

    def test_a_second_run_judges_and_signs_nothing(self):
        self.place()
        self.change("redistribution")
        self.again()
        before = self.journal(self.name)
        code, summary, _ = self.again()
        self.assertEqual(
            (code, summary["replayed"], summary["signed"]),
            (0, 0, 0),
        )
        self.assertEqual(self.verbs(), ["knock reconcile"])
        self.assertEqual(self.journal(self.name), before)

    def test_a_missing_report_is_reported_never_passing(self):
        self.place()
        shutil.rmtree(self.results / "reports")
        self.change("redistribution")
        code, summary, _ = self.again()
        self.assertEqual((code, summary["signed"]), (0, 0))
        last = self.journal(self.name)[-1]
        self.assertEqual(
            (last["state"], last["reason"], last["standing"]),
            ("inconclusive", "uske/report-missing", True),
        )
        self.assertNotIn("knock sign-verdicts", self.verbs())

    def alter(self) -> None:
        for kept in (self.results / "reports").rglob("*.json"):
            kept.write_text("{}")

    def test_an_altered_report_is_never_replayed(self):
        self.place()
        self.alter()
        self.change("redistribution")
        code, summary, _ = self.again()
        self.assertEqual((code, summary["signed"]), (0, 0))
        last = self.journal(self.name)[-1]
        self.assertEqual(
            (last["state"], last["reason"], last["standing"]),
            ("inconclusive", "uske/report-altered", True),
        )
        self.assertNotIn("regis evaluate", self.verbs())
        self.assertNotIn("knock sign-verdicts", self.verbs())

    def test_a_verdict_due_on_an_altered_report_is_recorded_once_and_not_signed(self):
        self.place()
        self.change("redistribution")
        with mock.patch.dict(os.environ, {"FAKE_FAIL": "sign"}):
            self.again()  # replayed, its verdict not signed
        self.alter()
        code, summary, err = self.again()
        self.assertEqual((code, summary["signed"]), (0, 0))
        self.assertIn("uske/report-altered", err)
        before = self.journal(self.name)
        self.assertEqual(
            (before[-1]["reason"], before[-1]["standing"]),
            ("uske/report-altered", True),
        )
        self.again()
        self.assertEqual(self.journal(self.name), before)

    def test_a_failed_replay_writes_nothing_and_is_tried_again(self):
        self.place()
        self.change("redistribution")
        before = self.journal(self.name)
        self.verdicts(**{D4: "fail"})
        code, summary, _ = self.again()
        self.assertEqual((code, summary["outcome"]), (1, "failed"))
        self.assertEqual(self.journal(self.name), before)
        self.verdicts()
        code, summary, _ = self.again()
        self.assertEqual((code, summary["signed"]), (0, 1))

    def test_without_a_key_of_its_own_uske_signs_nothing(self):
        """*No key for the re-judgments*: the decision is kept, and the verdict stays due."""
        self.place()
        self.change("redistribution")
        os.environ["USKE_KNOCK_SIGN_CMD"] = ""
        code, summary, err = self.again()
        self.assertEqual((code, summary["replayed"], summary["signed"]), (1, 1, 0), err)
        self.assertNotIn("knock sign-verdicts", self.verbs())
        for setting in ("USKE_KNOCK_SIGN_CMD", "KNOCK_ATTEST_ADMISSION_SIGNER"):
            self.assertIn(setting, err)
        os.environ["USKE_KNOCK_SIGN_CMD"] = SIGNER
        code, summary, _ = self.again()
        self.assertEqual((code, summary["replayed"], summary["signed"]), (0, 0, 1))

    def test_the_admission_command_never_signs_a_re_judgment(self):
        self.place()
        os.environ["USKE_KNOCK_SIGN_CMD"] = "knock"
        out = io.StringIO()
        with contextlib.redirect_stderr(out), contextlib.redirect_stdout(io.StringIO()):
            code = cli.main(
                ["screen", "--policy", str(REDISTRIBUTION), "--results", str(self.results),
                 "--playbooks", str(self.playbooks)]
            )  # fmt: skip
        self.assertEqual(code, 1)
        self.assertIn("USKE_KNOCK_SIGN_CMD", out.getvalue())

    def test_a_signature_that_failed_is_due_without_another_replay(self):
        self.place()
        self.change("redistribution")
        for failure in ({"FAKE_FAIL": "sign"},
                        {"FAKE_SIGNED": json.dumps({placed(D4): "failed"})},
                        {"FAKE_SIGNED": json.dumps({placed(D4): "refused"})}):  # fmt: skip
            with self.subTest(failure), mock.patch.dict(os.environ, failure):
                code, summary, _ = self.again()
                self.assertEqual((code, summary["signed"]), (1, 0))
        code, summary, _ = self.again()
        self.assertEqual(
            (code, summary["replayed"], summary["signed"]),
            (0, 0, 1),
        )
        self.assertNotIn("regis evaluate", self.verbs())

    def test_an_image_gone_from_the_registry_is_asked_for_once(self):
        self.place()
        self.change("redistribution")
        with mock.patch.dict(
            os.environ, {"FAKE_SIGNED": json.dumps({placed(D4): "absent"})}
        ):
            self.assertEqual(self.again()[0], 0)
        self.assertEqual(self.journal(self.name)[-1]["removed"], placed(D4))
        self.change("redistribution")
        self.again()
        self.assertEqual(self.verbs(), ["knock reconcile"])

    def test_a_placed_image_someone_decided_on_is_left_alone(self):
        self.place()
        decided = {
            k: v for k, v in self.journal(self.name)[-1].items()
            if k not in ("placed", "destination", "report")
        }  # fmt: skip
        with (self.results / f"{self.name}.jsonl").open("a") as out:
            out.write(
                dumps(
                    {
                        **decided,
                        "state": "placed-by-exception",
                        "arbitration": {"by": "jdoe", "why": "needed"},
                    }
                )
                + "\n"
            )
        self.change("redistribution")
        self.again()
        self.assertEqual(self.verbs(), ["knock reconcile"])

    def test_a_repaired_image_is_replayed_on_its_own_report(self):
        only_a_source_to_repair(self.tmp)
        self.verdicts(**{D2: "repairable", held(D2): "direct"})
        self.judged(STANDARD)
        os.environ["FAKE_PLANS"] = str(self.tmp / "none")
        self.change("standard")
        self.verdicts(**{D2: "repairable", held(D2): "repairable"})
        self.judged(STANDARD)
        decided, signed = self.journal("fixture-standard")[-2:]
        self.assertEqual(
            (decided["digest"], decided["state"], signed["signed"]),
            (held(D2), "remediation-required", held(D2)),
        )
        self.assertNotIn("repairable", decided)

    def test_judge_only_replays_nothing(self):
        self.place()
        self.change("redistribution")
        self.calls_file.unlink()
        self.screen("--policy", str(REDISTRIBUTION), "--playbooks",
                    str(self.playbooks), "--judge-only")  # fmt: skip
        self.assertNotIn("regis evaluate", self.verbs())


class Renewed(Placing):
    """*A verdict is renewed before its readers refuse it*."""

    def renew(self, *argv: str, after: str = "20d") -> tuple[int, list[dict], str]:
        """One pass: its code, the plan then each policy's summary, and its messages."""
        self.calls_file.unlink(missing_ok=True)
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(
                ["renew", "--policies", str(FIXTURES), "--results", str(self.results),
                 "--work", str(self.work), "--playbooks", str(self.playbooks),
                 "--renew-after", after, *argv]
            )  # fmt: skip
        return (
            code,
            [json.loads(x) for x in out.getvalue().splitlines()],
            err.getvalue(),
        )

    def reports_say(self, date: str) -> None:
        """regis dates its analyses `date`, whatever the report it writes."""
        os.environ["FAKE_ANALYZED_AT"] = date
        self.addCleanup(os.environ.pop, "FAKE_ANALYZED_AT", None)

    def place_long_ago(self) -> None:
        self.reports_say("2026-01-01T00:00:00+00:00")
        self.place()
        self.reports_say(datetime.now(UTC).isoformat())

    def test_an_old_image_is_analyzed_where_it_is_and_signed(self):
        self.place_long_ago()
        code, [plan, done], err = self.renew()
        self.assertEqual(code, 0, err)
        self.assertEqual(
            (plan["due"], plan["selected"], plan["oldest"]),
            (1, 1, "2026-01-01T00:00:00Z"),
        )
        self.assertEqual((done["renewed"], done["signed"]), (1, 1))
        self.assertEqual(
            shlex.split(self.calls()[0])[:3],
            ["regis", "analyze", f"{self.image}@{placed(D4)}"],
        )
        decided, signed = self.journal(self.name)[-2:]
        self.assertEqual(
            (decided["digest"], decided["source"], decided["standing"]),
            (placed(D4), D4, True),
        )
        self.assertGreater(decided["analyzed_at"], "2026-12-31")
        self.assertEqual(
            (signed["signed"], signed["report"]), (placed(D4), decided["report"])
        )
        # renewed: the next pass has nothing to do
        code, [plan], _ = self.renew()
        self.assertEqual((code, plan["due"], self.calls()), (0, 0, []))

    def test_a_recent_image_is_left_alone(self):
        self.reports_say(datetime.now(UTC).isoformat())
        self.place()
        self.assertEqual(self.renew()[1][0]["due"], 0)

    def test_an_image_that_now_fails_is_signed_failed(self):
        for name in ("rejected", "repairable"):
            with self.subTest(name):
                shutil.rmtree(self.results, ignore_errors=True)
                os.environ.pop("FAKE_PLANS", None)
                self.verdicts()
                self.place_long_ago()
                self.verdicts(**{placed(D4): name})
                self.assertEqual(self.renew()[0], 0)
                decided = self.journal(self.name)[-2]
                self.assertNotEqual(decided["state"], "direct-placement")
                self.assertNotIn("repairable", decided)
                [entry] = json.loads(
                    (self.work / "verdicts" / f"{self.name}.json").read_text()
                )["entries"]
                self.assertEqual(
                    (entry["digest"], entry["result"]), (placed(D4), "FAILED")
                )

    def test_a_failed_analysis_signs_nothing_and_is_tried_again(self):
        self.place_long_ago()
        self.verdicts(**{placed(D4): "fail"})
        with mock.patch.dict(
            os.environ, {"FAKE_SIGNED": json.dumps({placed(D4): "unchanged"})}
        ):
            for _ in range(2):  # each attempt is recorded
                before = len(self.journal(self.name))
                code, [plan, done], err = self.renew()
                self.assertEqual((code, plan["due"], done["signed"]), (0, 1, 0), err)
                last = self.journal(self.name)[before:]
                self.assertEqual(
                    [(x["state"], x["reason"]) for x in last],
                    [("inconclusive", "regis/exit-3")],
                )
        self.verdicts()
        self.assertEqual(self.renew()[1][1]["signed"], 1)

    def test_an_image_gone_is_recorded_and_never_analyzed_again(self):
        self.place_long_ago()
        self.verdicts(**{placed(D4): "fail"})
        with mock.patch.dict(
            os.environ, {"FAKE_SIGNED": json.dumps({placed(D4): "absent"})}
        ):
            self.assertEqual(self.renew()[0], 0)
        self.assertEqual(self.journal(self.name)[-1]["removed"], placed(D4))
        self.assertEqual(self.renew()[1][0]["due"], 0)

    def test_a_signature_that_failed_is_due_without_another_analysis(self):
        self.place_long_ago()
        with mock.patch.dict(os.environ, {"FAKE_FAIL": "sign"}):
            self.assertEqual(self.renew()[0], 1)
        code, summary, _ = self.again()  # the next screening signs it
        self.assertEqual((code, summary["signed"]), (0, 1))
        self.assertNotIn("regis analyze", self.verbs())

    def test_what_a_replay_could_not_conclude_on_is_analyzed_at_any_age(self):
        self.reports_say(datetime.now(UTC).isoformat())
        self.place()
        shutil.rmtree(self.results / "reports")
        self.change("redistribution")
        self.again()  # uske/report-missing
        code, [plan, done], _ = self.renew()
        self.assertEqual((code, plan["due"], done["signed"]), (0, 1, 1))

    def test_what_rests_on_an_altered_report_is_analyzed_at_any_age(self):
        self.reports_say(datetime.now(UTC).isoformat())
        self.place()
        self.change("redistribution")
        with mock.patch.dict(os.environ, {"FAKE_FAIL": "sign"}):
            self.again()
        for kept in (self.results / "reports").rglob("*.json"):
            kept.write_text("{}")
        self.again()  # uske/report-altered
        code, [plan, done], _ = self.renew()
        self.assertEqual((code, plan["due"], done["signed"]), (0, 1, 1))

    def test_an_age_or_a_limit_that_means_nothing_is_refused(self):
        for after in ("20", "0d", "99999999999d", "soon"):
            self.assertEqual(self.renew(after=after)[0], 1)
        with self.assertRaises(SystemExit):
            self.renew("--limit", "0")

    def test_the_steps_write_the_same_lines(self):
        self.place_long_ago()
        by_steps = self.tmp / "steps"
        shutil.copytree(self.results, by_steps)
        self.renew("--run", "r1")
        work, since = self.tmp / "work2", datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        policy = ("--policy", str(REDISTRIBUTION))
        at = ("--results", str(by_steps))
        plan = step("renew-plan", "--policies", str(FIXTURES), *at, "--playbooks",
                    str(self.playbooks), "--renew-after", "20d")  # fmt: skip
        [chosen] = plan["policies"]
        [item] = step("renew-pending", *policy, *at, "--digests", chosen["digests"])
        out = work / "report"
        tool("regis", "analyze", item["target"], "--playbook", "p", "-D", str(out),
             "-o", "report.{format}", "--html", "--markdown")  # fmt: skip
        line = step("classify", "--playbook", str(self.playbooks / "redistribution.yaml"),
                    "--ref", item["ref"], "--digest", item["digest"], "--report",
                    str(out / "report.json"), "--keep-reports", str(work / "kept"), *policy,
                    "--regis-exit", "0", "--standing-source", item["source"],
                    "--run", "r1")  # fmt: skip
        (work / "lines").mkdir()
        (work / "lines" / "a.json").write_text(json.dumps(line))
        step("record", *policy, *at, "--since", since, "--run", "r1", "--lines",
             str(work / "lines"), "--reports", str(work / "kept"))  # fmt: skip
        document = work / "verdicts.json"
        self.assertEqual(
            step("verdicts", *policy, *at, "--out", str(document), "--renewed", "r1")["due"], 1
        )  # fmt: skip
        signed = work / "signed.json"
        tool(
            "knock",
            "sign-verdicts",
            "--rejudgments",
            str(document),
            "--out",
            str(signed),
        )
        step(
            "record",
            *policy,
            *at,
            "--since",
            since,
            "--run",
            "r1",
            "--signed",
            str(signed),
        )
        path = by_steps / f"{self.name}.jsonl"
        self.assertEqual(
            without_ts(results.read(path)[-2:]),
            without_ts(self.journal(self.name)[-2:]),
        )


class Exceptions(Fakes):
    """A person places an image despite its verdict (change `hand-knock-exceptions`)."""

    NAME = "fixture-standard"
    LINE = {  # noqa: RUF012
        "ts": "2026-10-10T16:13:29Z",
        "ref": "harbor.example/producer/app:1.1",
        "digest": D2,
        "state": "placed-by-exception",
        "ruleset": "none",
        "arbitration": {"by": "cao-data", "reason": "Accepted until 1.2."},
    }

    def setUp(self) -> None:
        super().setUp()
        self.repo = self.tmp / "policies"
        self.repo.mkdir()
        shutil.copy(STANDARD, self.repo)
        self.verdicts(**{D1: "rejected", D2: "rejected", D3: "rejected"})
        self.go()
        self.assertFalse(self.applied())
        self.calls_file.unlink()

    def go(self) -> dict:
        code, out, err = self.screen("--policy", str(STANDARD))
        self.assertEqual(code, 0, err)
        self.err = err
        return out[0]

    def applied(self) -> list[str]:
        return [c for c in self.calls() if "--apply-plan" in c]

    def merge(self, *lines: dict) -> None:
        """Lines merged in the policies repository, and the import that opens the screening."""
        path = self.repo / "standard.journal.jsonl"
        with path.open("a") as out:
            out.writelines(json.dumps(line) + "\n" for line in lines)
        with contextlib.redirect_stdout(io.StringIO()):
            code = cli.main(
                ["import", "--policies", str(self.repo),
                 "--results", str(self.results), "--run", "I"]
            )  # fmt: skip
        self.assertEqual(code, 0)

    def approved(self) -> list[dict]:
        path = self.work / "plans" / f"{self.NAME}.approved.json"
        return json.loads(path.read_text())["operations"]

    def last(self, digest: str) -> dict:
        return [x for x in self.journal(self.NAME) if x["digest"] == digest][-1]

    def test_a_merged_line_places_the_image_and_records_its_digest(self):
        self.merge(self.LINE)
        self.assertEqual(self.go()["approved"], 1)
        [op] = self.approved()
        self.assertEqual(op["sourceDigest"], D2)
        self.assertEqual(
            op["exception"],
            {
                "by": "cao-data",
                "why": "Accepted until 1.2.",
                "at": "2026-10-10T16:13:29Z",
            },
        )
        self.assertNotIn("evidence", op)
        self.assertEqual(self.last(D2)["state"], "placed-by-exception")
        self.assertEqual(self.last(D2)["placed"], placed(D2))
        self.assertFalse([c for c in self.calls() if c.startswith("regis")])

        # the next screening judges nothing, and adds no line
        before = self.journal(self.NAME)
        self.go()
        self.assertEqual(self.journal(self.NAME), before)

    def test_a_copied_reason_does_not_make_the_source_sound(self):
        self.merge({**self.LINE, "reason": "uske/transformation-refused"})
        self.go()
        [op] = self.approved()
        self.assertEqual(op["exception"]["by"], "cao-data")

    def test_a_new_digest_of_the_tag_is_judged(self):
        self.merge(self.LINE)
        plans = self.tmp / "plans"
        plans.mkdir()
        source = HERE / f"fixtures/fakes/plans/{self.NAME}.json"
        plan = json.loads(source.read_text())
        plan["operations"][1]["sourceDigest"] = D5
        (plans / source.name).write_text(json.dumps(plan))
        os.environ["FAKE_PLANS"] = str(plans)
        self.verdicts(**{D5: "rejected"})
        self.assertEqual(self.go()["judged"], 1)
        self.assertEqual(self.last(D5)["state"], "rejected")
        self.assertFalse(self.applied())

    def test_an_abandoned_or_rejected_image_stays_withheld(self):
        self.merge(
            self.LINE,
            {**self.LINE, "ts": "2026-10-11T00:00:00Z", "state": "abandoned"},
            {**self.LINE, "digest": D1, "state": "rejected"},
        )
        self.assertEqual(self.go()["approved"], 0)
        self.assertFalse(self.applied())

    def test_an_image_the_transit_would_hold_is_withheld(self):
        self.merge(self.LINE)
        plans = self.tmp / "plans"
        plans.mkdir()
        source = HERE / f"fixtures/fakes/plans/{self.NAME}.json"
        plan = json.loads(source.read_text())
        plan["operations"][1]["staged"] = True
        (plans / source.name).write_text(json.dumps(plan))
        os.environ["FAKE_PLANS"] = str(plans)
        self.assertEqual(self.go()["approved"], 0)
        self.assertIn("1 exception(s) withheld: the transform", self.err)
        self.assertEqual(self.last(D2)["state"], "placed-by-exception")

    def test_an_incomplete_line_written_straight_to_the_journal_is_withheld(self):
        """knock refuses the whole plan on an incomplete exception: none is handed over."""
        line = {**self.LINE, "ts": "2027-06-01T00:00:00Z", "arbitration": {"by": "x"}}
        with (self.results / f"{self.NAME}.jsonl").open("a") as out:
            out.write(dumps(line, self.NAME) + "\n")
        self.assertEqual(self.go()["approved"], 0)
        self.assertIn("1 exception(s) withheld: the journal line", self.err)
