"""`uske screen`: one policy's screening, the steps of the workflow's `policy` template, in order.

The decisions are the subcommands' own (`classify_lines`, `record_lines`, `approve_plan`,
`approve_staged`); this module only launches `regis` and `knock` by their command lines, reads
the files they write and their exit codes, and keeps the journal ahead of every placement: an
operation is applied or promoted only once the verdicts that approve it are written, and the
`USKE_AFTER_RECORD` hook has succeeded (change `screen-and-policy-fan-out`, D1 to D6).
"""

from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from uske import gate, journal, playbooks, policies, renewal, reports, results
from uske.cli import (
    Failure,
    Refused,
    approve_plan,
    approve_staged,
    check_signed,
    classify_lines,
    current_ruleset,
    due_verdicts,
    plan_replay,
    read_plan,
    read_staged,
    record_lines,
    replayed_lines,
    target,
)

NO_VERDICT_KEY = (
    "uske has no key of its own to sign them, and never signs with the admission's. Set "
    "USKE_KNOCK_SIGN_CMD to a knock command whose KNOCK_ATTEST_SIGNER and KNOCK_ATTEST_KEY_REF "
    "name that key, and whose KNOCK_ATTEST_ADMISSION_SIGNER names who admits "
    "(docs/how-to/operate.md, Sign the re-judgments)"
)


@dataclass(frozen=True)
class Tools:
    """The command prefix of each tool; the arguments are appended, no shell runs them (D2)."""

    regis: list[str]
    knock: list[str]
    # knock again, holding the key that signs re-judgments and cannot admit; empty: none is signed
    sign: list[str] = field(default_factory=list)

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> Tools:
        def prefix(variable: str, name: str) -> list[str]:
            value = env.get(variable, "").strip()
            return shlex.split(value) if value else [name]

        return cls(
            prefix("USKE_REGIS_CMD", "regis"),
            prefix("USKE_KNOCK_CMD", "knock"),
            shlex.split(env.get("USKE_KNOCK_SIGN_CMD", "")),
        )

    def check(self) -> None:
        """Both commands are found before any step: a missing one fails before the journal."""
        for name, prefix in (("regis", self.regis), ("knock", self.knock)):
            if shutil.which(prefix[0]) is None:
                raise Failure(
                    f"{name}: command not found: {prefix[0]} "
                    f"(put it on PATH, or set USKE_{name.upper()}_CMD)"
                )
        if self.sign and shutil.which(self.sign[0]) is None:
            raise Failure(f"USKE_KNOCK_SIGN_CMD: command not found: {self.sign[0]}")
        if self.sign == self.knock:
            raise Failure(
                "USKE_KNOCK_SIGN_CMD is the same command as USKE_KNOCK_CMD: re-judgments would "
                "be signed with the admission key. Give it a key of its own"
            )


def launch(command: list[str], env: Mapping[str, str] | None = None) -> int:
    """Run `command`, its output streamed to stderr (fd 2): stdout is uske's. Its exit code, 127
    if it could not start. A failure names the whole command line, the first clue when a prefix
    mounts a path elsewhere (review, finding 2)."""
    line = shlex.join(command)
    sys.stdout.flush()
    sys.stderr.flush()
    try:
        done = subprocess.run(
            command,
            stdout=2,
            env=dict(env) if env is not None else None,
            check=False,
        )
    except OSError as exc:
        print(f"failed to start: {line}: {exc}", file=sys.stderr)
        return 127
    if done.returncode:
        print(f"exit {done.returncode}: {line}", file=sys.stderr)
    return done.returncode


def inside(path: Path, root: Path) -> Path:
    """`path`, once checked to stay under `root`: a name or a digest is never a way out."""
    if not path.resolve().is_relative_to(root.resolve()):
        raise Failure(f"{path}: outside {root}")
    return path


class _Paths:
    """The policy's files under the work directory, laid out as `/work` in the workflow (D3)."""

    def __init__(self, work: Path, name: str) -> None:
        self.work = work
        self.policy = work / "policies" / name
        self.plan = work / "plans" / f"{name}.json"
        self.approved = work / "plans" / f"{name}.approved.json"
        self.approve_lines = work / "approve-lines" / f"{name}.json"
        self.lines = work / "lines" / name
        self.staged_lines = work / "staged-lines" / name
        self.staged = work / "staged" / f"{name}.json"
        self.staged_approved = work / "staged" / f"{name}.approved.json"
        self.staged_approve_lines = work / "staged-approve-lines" / f"{name}.json"
        self.applied = work / "applied" / f"{name}.json"
        self.replay = work / "replay" / name
        self.rejudgments = work / "verdicts" / f"{name}.json"
        self.signed = work / "verdicts" / f"{name}.signed.json"
        for path in vars(self).values():
            inside(path, work)

    def clear(self) -> None:
        """A reused work directory must not replay an earlier screening's files."""
        for directory in (self.lines, self.staged_lines):
            shutil.rmtree(directory, ignore_errors=True)
        for path in (
            self.plan,
            self.approved,
            self.approve_lines,
            self.staged,
            self.staged_approved,
            self.staged_approve_lines,
            self.applied,
            self.rejudgments,
            self.signed,
        ):
            path.unlink(missing_ok=True)
        # knock's --plan-out, --staged-out and --applied-out do not create their directory
        for directory in ("plans", "staged", "applied", "verdicts"):
            (self.work / directory).mkdir(parents=True, exist_ok=True)

    def report(self, key: str) -> Path:
        return inside(self.work / "reports" / key, self.work / "reports")


class _Screening:
    def __init__(
        self,
        policy: policies.Policy,
        work: Path,
        results_dir: str | Path,
        playbooks_dir: Path,
        transit: str | None,
        epoch: str,
        run: str,
        tools: Tools,
        after_record: str | None,
        judge_only: bool,
        since: str,
        instance: str,
    ) -> None:
        self.policy = policy
        self.work = work
        self.paths: _Paths  # set by steps(): its checks are failures of this policy
        self.results = results_dir
        self.store = journal.open_store(results_dir)
        self.since = since
        self.instance = instance  # the journal lines' CloudEvents source (ADR-0033)
        self.playbooks = playbooks_dir
        self.transit = transit
        self.epoch = epoch
        self.run = run
        self.tools = tools
        self.after_record = after_record
        self.judge_only = judge_only
        self.summary: dict = {
            "policy": policy.name,
            "judged": 0,
            "approved": 0,
            "ordered": 0,
            "promoted": 0,
            "replayed": 0,
            "signed": 0,
            "outcome": "ok",
        }
        self.verdicts: list[dict] = []

    def screen(self, steps: Callable[[], None] | None = None) -> dict:
        """Run `steps`, a whole screening by default; the policy's summary."""
        try:
            (steps or self.steps)()
        except (Failure, OSError, journal.JournalError) as exc:
            print(f"error: {self.policy.name}: {exc}", file=sys.stderr)
            self.summary["outcome"] = "failed"
        except (KeyError, TypeError, ValueError) as exc:
            # a file a tool wrote, not in the shape uske reads: this policy fails, not the others
            print(
                f"error: {self.policy.name}: unexpected input: "
                f"{type(exc).__name__}: {exc}",
                file=sys.stderr,
            )
            self.summary["outcome"] = "failed"
        if self.judge_only:
            return {
                "policy": self.policy.name,
                "lines": self.verdicts,
                "outcome": self.summary["outcome"],
            }
        return self.summary

    def steps(self) -> None:
        name = self.policy.name
        self.paths = p = _Paths(self.work, name)
        if isinstance(self.store, journal.DirStore):
            inside(results.path_for(self.store.root, name), self.store.root)
        p.clear()
        # prepare
        p.policy.mkdir(parents=True, exist_ok=True)
        (p.policy / "policy.yaml").write_text(
            yaml.safe_dump(
                gate.prepare(self.policy), sort_keys=False, allow_unicode=True
            )
        )
        # plan
        if launch(
            [*self.tools.knock, "reconcile", str(p.policy), "--plan-out", str(p.plan)]
        ):
            raise Failure("knock reconcile --plan-out failed")
        # pending, resolve
        found = gate.candidates(read_plan(str(p.plan)), self.policy)
        playbook = playbooks.resolve(self.policy.track, self.playbooks)
        ruleset = current_ruleset(playbook)
        todo = [target(c) for c in results.pending(found, self.journal(), ruleset)]
        # evaluate, unevaluated
        for item in todo:
            self.evaluate(item, playbook, p.lines)
        if self.judge_only:  # judged, never recorded nor placed
            return
        # record
        self.record("record", lines=p.lines)
        # approve
        approved, count = approve_plan(
            self.policy,
            self.results,
            p.plan,
            self.transit or "",
            self.epoch,
            self.run,
            p.approve_lines,
            p.approved.parent,
        )
        p.approved.write_text(json.dumps(approved, indent=2))
        self.summary["approved"], self.summary["ordered"] = (
            count["approved"],
            count["ordered"],
        )
        if not self.transit and count["discarded"].get("no-transit"):
            print(
                f"warning: {name}: {count['discarded']['no-transit']} source(s) to repair "
                "recorded inconclusive (uske/no-transit): pass --transit to have them repaired",
                file=sys.stderr,
            )
        for cause in ("report-missing", "report-altered"):
            if count["discarded"].get(cause):
                print(
                    f"warning: {name}: {count['discarded'][cause]} source(s) without a "
                    f"judged report to hand knock, recorded inconclusive (uske/{cause})",
                    file=sys.stderr,
                )
        # record-approve
        self.record("record-approve", lines=p.approve_lines)
        placed = not count["approved"] or self.place(count, playbook)
        # replay: the images already placed, whatever this plan placed
        self.replay(playbook)
        # place-failed: once everything held has been handled
        if not placed:
            raise Failure(f"knock reconcile --apply-plan failed for {name}")

    def place(self, count: dict, playbook: Path | None) -> bool:
        """Apply the approved plan, second gate included; whether knock applied all of it."""
        p = self.paths
        # place, place-staged: the transit only when an operation is held for a verdict
        held = count["ordered"] + count["staged"]
        stage = (
            ["--stage-to", str(self.transit), "--staged-out", str(p.staged)]
            if held
            else []
        )
        placed = not launch(
            [
                *self.tools.knock,
                "reconcile",
                str(p.policy),
                "--apply-plan",
                str(p.approved),
                *stage,
                "--applied-out",
                str(p.applied),
            ]
        )
        # record-applied: what was placed is recorded, even when the apply failed
        self.record("record-applied", applied=p.applied)
        # second-gate
        if held:
            self.second_gate(playbook)
        return placed

    def replay(self, playbook: Path | None) -> None:
        """Judge the placed images again when the playbook changed, on the reports kept, and
        have knock sign the verdicts due."""
        p = self.paths
        # replay-plan
        owed = plan_replay(self.policy, self.results, playbook, p.replay)
        failed: list[str] = []
        if playbook is not None and owed["replay"] + owed["missing"]:
            # replay
            for kept in sorted(p.replay.glob("*/kept.json")):
                launch(
                    [
                        *self.tools.regis,
                        "evaluate",
                        str(kept),
                        "--playbook",
                        str(playbook),
                        "-D",
                        str(kept.parent),
                        "-o",
                        "report.{format}",
                        "--html",
                    ]
                )
            # replay-record
            lines, failed = replayed_lines(
                self.policy, self.results, playbook, p.replay, self.run
            )
            written = p.replay / "lines.json"
            written.write_text(json.dumps(lines, ensure_ascii=False))
            self.record("record-replayed", lines=written)
            self.summary["replayed"] = len(lines)
        self.sign()
        if failed:
            raise Failure(f"no report from the replay of {', '.join(failed)}")

    def sign(self, renewed: str = "") -> None:
        """Have knock sign the verdicts due on the placed images, and record them."""
        p = self.paths
        # verdicts
        count = due_verdicts(self.policy, self.results, p.rejudgments, renewed)
        if count["due"]:
            if not self.tools.sign:
                raise Failure(
                    f"{count['due']} verdict(s) due, none signed: {NO_VERDICT_KEY}"
                )
            # sign, record-signed
            launch(
                [
                    *self.tools.sign,
                    "sign-verdicts",
                    "--rejudgments",
                    str(p.rejudgments),
                    "--out",
                    str(p.signed),
                ]
            )
            if not p.signed.is_file():
                raise Failure(f"knock sign-verdicts failed for {self.policy.name}")
            self.summary["signed"] = self.record("record-signed", signed=p.signed)
            check_signed(p.signed)

    def renew(self, digests: list[str]) -> None:
        """Analyze these placed images again, record, and have knock sign: the template `renew`
        of deploy/base/renewal.yaml."""
        p = self.paths = _Paths(self.work, self.policy.name)
        p.clear()
        # pending, resolve
        todo = renewal.targets(self.journal(), digests)
        playbook = playbooks.resolve(self.policy.track, self.playbooks)
        # evaluate
        for item in todo:
            self.evaluate(
                {k: v for k, v in item.items() if k != "source"}
                | {"standingSource": item["source"]},
                playbook,
                p.lines,
            )
        # record; one line lost to a later one withholds no signature of the others
        refused: Refused | None = None
        try:
            self.record("record-renewed", lines=p.lines)
        except Refused as exc:
            refused = exc
        # verdicts, signed
        self.sign(renewed=self.run)
        if refused:
            raise refused

    def second_gate(self, playbook: Path | None) -> None:
        p = self.paths
        # pending
        found = gate.staged_candidates(read_staged(str(p.staged)), self.policy)
        ruleset = current_ruleset(playbook)
        held = [target(c) for c in results.pending(found, self.journal(), ruleset)]
        # evaluate: a held image by its own digest
        for item in held:
            self.evaluate(item, playbook, p.staged_lines)
        # record
        self.record("record-held", lines=p.staged_lines)
        # approve
        approved, count = approve_staged(
            self.policy,
            self.results,
            p.staged,
            p.staged_approved.parent,
            self.run,
            p.staged_approve_lines,
        )
        p.staged_approved.write_text(json.dumps(approved, indent=2))
        # record-withheld
        if count["withheld"]:
            self.record("record-withheld", lines=p.staged_approve_lines)
        if not count["approved"]:
            return
        # promote
        if launch(
            [
                *self.tools.knock,
                "promote",
                str(p.policy),
                "--staged",
                str(p.staged_approved),
            ]
        ):
            raise Failure(f"knock promote failed for {self.policy.name}")
        # record-promoted
        self.record("record-promoted", promoted=p.staged_approved)
        self.summary["promoted"] = count["approved"]

    def journal(self) -> list[dict]:
        return self.store.read(self.policy.name)

    def evaluate(self, item: dict, playbook: Path | None, lines_dir: Path) -> None:
        """One digest judged; its lines written where `record` reads them."""
        digest, source_digest = item["digest"], item.get("source", "")
        if playbook is None:
            # unknown track: never sent to regis (D-21)
            lines = classify_lines(
                None, item["ref"], digest, None, None, 0, "", "", "", self.run
            )
        else:
            out = self.paths.report(item["key"])
            shutil.rmtree(out, ignore_errors=True)  # never read an earlier report
            out.mkdir(parents=True)
            code = launch(
                [
                    *self.tools.regis,
                    "analyze",
                    item["target"],
                    "--playbook",
                    str(playbook),
                    "-D",
                    str(out),
                    "-o",
                    "report.{format}",
                    "--html",
                    "--markdown",
                ]
            )
            # a failed evaluation is recorded inconclusive, not lost (D-23)
            lines = classify_lines(
                playbook,
                item["ref"],
                digest,
                out / "report.json",
                self.keep_report(out, digest),
                code,
                item.get("sourceRef", ""),
                source_digest,
                item.get("epoch", ""),
                self.run,
                item.get("transformVersion", ""),
                standing_source=item.get("standingSource", ""),
            )
        lines_dir.mkdir(parents=True, exist_ok=True)
        (lines_dir / f"{item['key']}.json").write_text(
            json.dumps(lines if source_digest else lines[0], ensure_ascii=False)
        )
        self.summary["judged"] += 1
        self.verdicts.extend(lines)

    def keep_report(self, out: Path, digest: str) -> str | None:
        """Keep the reports next to the journal, before the line that cites them is written (D5).

        A judged-only screening writes nothing there: its line cites the work directory.
        """
        report, kept = out / "report.json", self.store
        if self.judge_only:
            kept = journal.DirStore(self.work / "kept")
        if isinstance(kept, journal.DirStore):
            inside(
                kept.root / "reports" / self.policy.name / digest, kept.root / "reports"
            )
        cited = reports.JudgedReports(kept, self.policy.name).keep(digest, report)
        if cited and self.judge_only:
            return str(kept.root / cited)
        return cited

    def record(
        self,
        step: str,
        *,
        lines: Path | None = None,
        applied: Path | None = None,
        promoted: Path | None = None,
        signed: Path | None = None,
    ) -> int:
        refused: Refused | None = None
        try:
            written, stale = record_lines(
                self.policy,
                self.results,
                lines,
                applied,
                promoted,
                self.run,
                self.since,
                signed=signed,
                instance=self.instance,
            )
        except Refused as exc:
            # the others are written: the hook sees them, then the policy stops
            written, stale, refused = exc.written, [], exc  # record_lines printed stale
        for message in stale:
            print(message, file=sys.stderr)
        if written:
            self.hook(step)
        if refused:
            raise refused
        return written

    def hook(self, step: str) -> None:
        """`USKE_AFTER_RECORD`, by the shell. The policy's name reaches it through the
        environment only: never interpolated into the command (review, finding 5)."""
        if not self.after_record:
            return
        env = {
            **os.environ,
            "USKE_POLICY": self.policy.name,
            "USKE_STEP": step,
            "USKE_RESULTS": str(self.results),
        }
        if launch(["sh", "-c", self.after_record], env):
            raise Failure("USKE_AFTER_RECORD failed: nothing more is placed")


def screen_policy(
    policy: policies.Policy,
    work: Path,
    results_dir: str | Path,
    playbooks_dir: Path,
    transit: str | None,
    epoch: str,
    run: str,
    tools: Tools,
    after_record: str | None,
    judge_only: bool,
    since: str = "",
    instance: str = "",
) -> dict:
    """Screen one policy; never raises for the policy's own failure.

    Returns `{"policy", "judged", "approved", "ordered", "promoted", "replayed", "signed",
    "outcome"}`, outcome `ok` or
    `failed`. `judged` counts every digest given a verdict line at either gate, the digests of an
    unknown track too, which are recorded without being sent to regis; with `judge_only`, `{"policy", "lines", "outcome"}`, the verdict lines it would have
    recorded.
    """
    return _Screening(
        policy,
        work,
        results_dir,
        playbooks_dir,
        transit,
        epoch,
        run,
        tools,
        after_record,
        judge_only,
        since,
        instance,
    ).screen()


def renew_policy(
    policy: policies.Policy,
    digests: list[str],
    work: Path,
    results_dir: str | Path,
    playbooks_dir: Path,
    run: str,
    tools: Tools,
    after_record: str | None,
    since: str,
    instance: str,
) -> dict:
    """Renew these placed images of one policy; never raises for the policy's own failure.

    Returns `{"policy", "renewed", "signed", "outcome"}`; `renewed` counts the analyses, those that
    did not conclude too."""
    job = _Screening(
        policy, work, results_dir, playbooks_dir, None, "", run, tools, after_record,
        False, since, instance,
    )  # fmt: skip
    summary = job.screen(lambda: job.renew(digests))
    return {
        "policy": policy.name,
        "renewed": summary["judged"],
        "signed": summary["signed"],
        "outcome": summary["outcome"],
    }
