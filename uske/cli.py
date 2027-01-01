"""One subcommand per workflow step, plus `decisions`, which reads the journal for a person.

JSON on stdout unless asked otherwise. A business outcome is never an exit code: rejected and
inconclusive exit 0. Exit 1 is a technical failure (Argo retries it), exit 2 a usage error
(argparse).
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import os
import shutil
import sys
import tempfile
from datetime import UTC, date, datetime
from pathlib import Path

import yaml
from pydantic import ValidationError

from uske import (
    census,
    decisions,
    dtsync,
    events,
    gate,
    github_issues,
    journal,
    notify,
    outcomes,
    playbooks,
    policies,
    renewal,
    reports,
    results,
    standing,
    telemetry,
)


class Failure(Exception):
    """A technical failure: exit 1."""


class Refused(Failure):
    """Lines lost to a later line: the others are written (`written`), the step still fails."""

    def __init__(self, message: str, written: int):
        super().__init__(message)
        self.written = written


def _json(value) -> None:
    print(json.dumps(value, ensure_ascii=False))


def read_json(path: str):
    try:
        return json.loads(Path(path).read_text())
    except (OSError, json.JSONDecodeError) as exc:
        raise Failure(f"{path}: {exc}") from exc


def read_knock(path: str, model: type[gate.BaseModel]) -> dict:
    """A document knock wrote, checked against `model`, its shape as uske reads it."""
    try:
        return gate.checked(model, read_json(path))
    except gate.KnockInputError as exc:
        raise Failure(f"{path}: {exc}") from exc


def read_plan(path: str) -> dict:
    """knock's ReconcilePlan (reconcile --plan-out)."""
    return read_knock(path, gate.ReconcilePlan)


def read_applied(path: str) -> dict:
    """knock's AppliedOperations (reconcile --applied-out)."""
    return read_knock(path, gate.AppliedOperations)


def read_signed(path: str) -> dict:
    """knock's SignedVerdicts."""
    return read_knock(path, standing.SignedVerdicts)


def read_staged(path: str) -> dict:
    """knock's StagedRebuilds. No file: knock held nothing, or did not get that far."""
    return (
        read_knock(path, gate.StagedRebuilds)
        if Path(path).exists()
        else {"entries": []}
    )


def _policy(path: str) -> policies.Policy:
    try:
        return policies.load(path)
    except policies.PolicyError as exc:
        raise Failure(str(exc)) from exc


def check_playbooks(directory: str) -> None:
    """A playbooks directory uske could not classify fails the screening before it starts."""
    try:
        playbooks.check(directory)
    except playbooks.PlaybookError as exc:
        raise Failure(str(exc)) from exc


def cmd_list(args) -> None:
    if args.playbooks:
        check_playbooks(args.playbooks)
    found, errors = policies.load_dir(args.policies)
    for error in errors:
        print(f"skipped: {error}", file=sys.stderr)
    _json([{"name": p.name, "path": str(p.path)} for p in found])


def _migrate(args) -> None:
    """Copy a whole journal, reports included, from one store to the other: events verbatim."""
    if args.policies:
        raise Failure("--from-results and --policies exclude each other")
    source, store = (
        journal.open_store(args.from_results),
        journal.open_store(args.results),
    )

    def key(event: dict) -> str:
        return json.dumps(event, sort_keys=True)

    todo = []  # everything is read before anything is written
    for name in source.names():
        try:
            lines = [json.loads(t) for _, _, t in source.raw(name)]
            for line in lines:
                events.unwrap(line)  # a line that is no event is never copied
        except (json.JSONDecodeError, events.EventError) as exc:
            raise Failure(f"{name}: {exc}") from exc
        # a set: a duplicate line collapses. Each policy's write is atomic (one segment or one
        # append), so a resumed migration never sees half a policy.
        have = {key(json.loads(t)) for _, _, t in store.raw(name)}
        todo.append((name, [x for x in lines if key(x) not in have]))
    report = []
    for name, fresh in todo:
        count = (
            store.append(name, fresh, rule=lambda _, new: (new, []), envelope=None)[0]
            if fresh
            else 0
        )
        report.append({"policy": name, "imported": count})
    present = set(store.report_keys())
    missing = [rel for rel in source.report_keys() if rel not in present]
    for rel in missing:
        store.put_report(rel, source.get_report(rel))
    copied = len(missing)
    _json([*report, {"reports": copied}])


def instance_of(args) -> str:
    """The URI naming this installation: --instance, else USKE_INSTANCE (ADR-0033)."""
    try:
        return events.check_instance(
            getattr(args, "instance", None) or os.environ.get(events.ENV)
        )
    except events.EventError as exc:
        raise Failure(str(exc)) from exc


def envelope(policy: policies.Policy, instance: str) -> events.Envelope:
    return events.Envelope(instance, policy.name, tuple(policies.owners(policy)))


def cmd_import(args) -> None:
    """Pour the hand-written lines next to each policy into its journal, one segment per policy."""
    if args.from_results:
        return _migrate(args)
    if not (args.policies and args.run_id):
        raise Failure("import needs --policies and --run, or --from-results")
    instance = instance_of(args)
    found, errors = policies.load_dir(args.policies)
    for error in errors:
        print(f"skipped: {error}", file=sys.stderr)
    todo = []
    for p in found:  # every file is read before anything is written
        written = Path(p.path).with_suffix(".journal.jsonl")
        if written.exists():
            try:
                todo.append((p, decisions.read_journal(written)))
            except decisions.JournalError as exc:
                raise Failure(str(exc)) from exc
    store = journal.open_store(args.results)
    report = []
    for p, lines in todo:
        name = p.name
        # a file line is already there under its own ts (a migrated journal) or as ts_origin
        known = {
            (x["digest"], x["state"], x.get("reason"), x.get(k))
            for x in store.read(name)
            for k in ("ts", "ts_origin")
        }
        fresh = [
            {**x, "ts_origin": x["ts"], "ts": _now(), "run": args.run_id}
            for x in lines
            if (x["digest"], x["state"], x.get("reason"), x["ts"]) not in known
        ]
        # every fresh line is written once, even a repeated state: its ts_origin is what
        # makes the import idempotent. ts is now, so nothing here is older than the journal.
        # The import wraps the hand-written lines in their envelope (ADR-0033).
        # ponytail: no lock between the read and the append; import runs before the fan-out
        # children, which hold the per-policy lock. Add a lock if import ever runs alongside.
        count = (
            store.append(
                name,
                fresh,
                rule=lambda _, new: (new, []),
                envelope=envelope(p, instance),
            )[0]
            if fresh
            else 0
        )
        report.append({"policy": name, "imported": count})
    _json(report)


def target(candidate: dict) -> dict:
    """What the workflow needs per digest: `regis` evaluates by digest, never by tag (D-24)."""
    repository = candidate["ref"]
    if ":" in repository.rsplit("/", 1)[-1]:
        repository = repository.rsplit(":", 1)[0]
    digest = candidate["digest"]
    return {
        **candidate,
        "target": f"{repository}@{digest}",
        "key": digest.split(":")[-1][:16],
    }


def current_ruleset(playbook: Path | None) -> str:
    """The fingerprint of the playbook the policy's track names now."""
    try:
        return playbooks.fingerprint(playbook.read_bytes() if playbook else None)
    except OSError as exc:
        raise Failure(f"{playbook}: {exc}") from exc


def cmd_pending(args) -> None:
    # a missing directory would read as an unknown track, and have every decision taken again
    check_playbooks(args.playbooks)
    policy = _policy(args.policy)
    ruleset = current_ruleset(playbooks.resolve(policy.track, args.playbooks))
    lines = journal.open_store(args.results).read(policy.name)
    if args.staged:
        found = gate.staged_candidates(read_staged(args.staged), policy)
    else:
        found = gate.candidates(read_plan(args.plan), policy)
    _json([target(c) for c in results.pending(found, lines, ruleset)])


def cmd_prepare(args) -> None:
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        yaml.safe_dump(
            gate.prepare(_policy(args.policy)), sort_keys=False, allow_unicode=True
        )
    )
    _json({"prepared": str(out)})


def cmd_resolve(args) -> None:
    policy = _policy(args.policy)
    playbook = playbooks.resolve(policy.track, args.playbooks)
    _json({"track": policy.track, "playbook": str(playbook) if playbook else None})


def classify_lines(
    playbook: Path | None,
    ref: str,
    digest: str,
    report: Path | None,
    cited: str | None,
    regis_exit: int,
    source_ref: str,
    source_digest: str,
    epoch: str,
    run: str,
    transform_version: str = "",
    replayed: bool = False,
    standing_source: str = "",
) -> list[dict]:
    """The result lines of one judged digest: one, or two when a held image closes its source.

    The report is read where regis wrote it; the line cites `cited`, where it was kept.
    `replayed`: the image is already placed, and its kept report was judged again.
    `standing_source`: the image is already placed, built from this digest, and was analyzed again.
    Unlike a replay, an analysis left unfinished can be run again: it decides nothing.
    """
    if bool(source_ref) != bool(source_digest):
        # half a pair would write an anonymous closing line, or silently skip the second gate
        raise Failure("--source-ref and --source-digest go together")
    report_path = report
    if playbook is None:
        # unknown track: never evaluated, recorded as such (D-21, D-23)
        ruleset = playbooks.fingerprint(None)
        report_path, document, rules = None, None, None
        outcome, reason = outcomes.Outcome.INCONCLUSIVE, "uske/unknown-track"
    else:
        try:
            raw = Path(playbook).read_bytes()
            rules = playbooks.parse(yaml.safe_load(raw), str(playbook))
        except (OSError, yaml.YAMLError, playbooks.PlaybookError) as exc:
            raise Failure(f"{playbook}: {exc}") from exc
        ruleset = playbooks.fingerprint(raw)
        try:
            document = json.loads(report_path.read_text()) if report_path else None
        except (OSError, json.JSONDecodeError):
            document = None  # unreadable is inconclusive, not a failure
        outcome, reason = outcomes.classify(
            document, rules, regis_exit, replayed=replayed
        )
    repairable = (
        outcome is outcomes.Outcome.REMEDIATION_REQUIRED
        # a repaired image is judged, never repaired again; nor is one already placed
        and not (source_digest or standing_source)
        and rules is not None
        and outcomes.repairable(document, playbooks.curable(rules))
    )
    line = results.ResultLine(
        ts=datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        ref=ref,
        digest=digest,
        state=outcome.value,
        ruleset=ruleset,
        reason=reason,
        # what a human opens, when the report was kept; else what was read, for a local run
        report=(cited or str(report_path)) if document is not None else None,
        run=run or None,  # Argo passes an empty string when it has none
        repairable=True if repairable else None,
        analyzed_at=outcomes.analyzed_at(document),
        standing=True if replayed or standing_source else None,
        source=standing_source or None,
    )
    if not source_digest:  # first gate; Argo passes an empty string
        return [line.to_dict()]
    lines = [
        dataclasses.replace(line, source=source_digest, epoch=epoch or None).to_dict()
    ]
    if outcome in (
        outcomes.Outcome.REMEDIATION_REQUIRED,
        outcomes.Outcome.REJECTED,
    ):
        # the held image was judged and refused. Repaired (an order's epoch): the source is
        # closed, one attempt only. Transformed only: the transform is at fault, not the
        # source, which is judged again under another transform version.
        lines.append(
            results.ResultLine(
                ts=line.ts,
                ref=source_ref,
                digest=source_digest,
                state=outcomes.Outcome.REJECTED.value,
                ruleset=ruleset,
                reason=gate.REMEDIATION_REFUSED
                if epoch
                else gate.TRANSFORMATION_REFUSED,
                report=line.report,
                run=line.run,
                rebuilt=digest,
                transform_version=None if epoch else transform_version or None,
            ).to_dict()
        )
    return lines


def cmd_classify(args) -> None:
    cited = None
    if args.keep_reports and args.report:
        if not args.policy:
            raise Failure("--keep-reports needs --policy")
        store = journal.DirStore(args.keep_reports)
        cited = reports.JudgedReports(store, _policy(args.policy).name).keep(
            args.digest, Path(args.report)
        )
    lines = classify_lines(
        Path(args.playbook) if args.playbook is not None else None,
        args.ref,
        args.digest,
        Path(args.report) if args.report else None,
        cited,
        args.regis_exit,
        args.source_ref,
        args.source_digest,
        args.epoch,
        args.run_id,
        args.transform_version,
        standing_source=args.standing_source,
    )
    # the first gate prints one line, a held image the list of its lines
    _json(lines if args.source_digest else lines[0])


def _now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def record_lines(
    policy: policies.Policy,
    results_dir: str | Path,
    lines: str | Path | None,
    applied: str | Path | None,
    promoted: str | Path | None,
    run: str,
    since: str = "",
    kept: str | Path | None = None,
    *,
    signed: str | Path | None = None,
    instance: str,
) -> tuple[int, list[str]]:
    """Append this screening's lines to the journal: how many were written, and the stale ones.

    `since` is the run's start, `%Y-%m-%dT%H:%M:%SZ`; a line another run or a hand wrote
    after it wins on its digest and is refused. `kept` is the directory where `classify` kept
    the reports: they go first, so a line never cites a report the results lack.
    """
    if not (lines or applied or promoted or signed):
        raise Failure("record needs --lines, --applied, --promoted or --signed")
    if run and not since:
        raise Failure(
            "record --run needs --since: the run's start, set once by the parent"
        )
    files: list[Path] = []
    if lines:
        source = Path(lines)
        # a directory holds one line per digest, written by each `classify` of the fan-out
        if source.is_dir():
            files = sorted(source.glob("*.json"))
        else:  # nothing written, a file or a directory, whatever its name: no line
            files = [source] if source.exists() else []
    found: list[dict] = []
    for f in files:
        value = read_json(str(f))
        found.extend(value if isinstance(value, list) else [value])
    store = journal.open_store(results_dir)
    existing = store.read(policy.name)
    if applied and Path(applied).exists():
        found.extend(
            gate.from_applied(
                read_applied(str(applied)),
                policy,
                existing,
                ts=_now(),
                run=run or None,
            )
        )
    if promoted:
        found.extend(
            gate.from_promoted(
                read_staged(str(promoted)),
                policy,
                existing,
                ts=_now(),
                run=run or None,
            )
        )
    if signed:
        found.extend(
            standing.from_signed(
                read_signed(str(signed)), existing, ts=_now(), run=run or None
            )[0]
        )
    for line in found:  # written by other steps of the run: read like any journal line
        try:
            decisions.FlatLine.model_validate(line)
        except ValidationError as exc:
            where = line.get("digest") if isinstance(line, dict) else None
            raise Failure(f"{where}: {gate.first_error(exc)}") from exc
    # by time, not by file name: two held images may close the same source, and `keep` drops a
    # line older than the one before it
    found.sort(key=lambda line: line["ts"])
    refused: list[str] = []
    if run:
        found, refused = results.overridden(existing, found, run, since)
    if kept:
        reports.JudgedReports(store, policy.name).transfer(Path(kept))
    written, stale = store.append(
        policy.name, found, envelope=envelope(policy, instance)
    )
    if refused:
        # the caller never sees `stale` once this raises: print it here, for record and screen alike
        for message in stale + [f"{policy.name}: {m}" for m in refused]:
            print(message, file=sys.stderr)
        raise Refused(
            f"{len(refused)} line(s) lost to a later line; nothing more is placed",
            written,
        )
    return written, stale


def _since(since: str) -> str:
    """The epoch the parent sets, in the journal's format; empty when there is none."""
    if not since:
        return ""
    try:
        return datetime.strptime(since, "%Y%m%dT%H%M%SZ").strftime("%Y-%m-%dT%H:%M:%SZ")
    except ValueError as exc:
        raise Failure(f"--since must be %Y%m%dT%H%M%SZ, got {since!r}") from exc


def cmd_record(args) -> None:
    written, stale = record_lines(
        _policy(args.policy),
        args.results,
        args.lines,
        args.applied,
        args.promoted,
        args.run_id,
        _since(args.since),
        args.reports,
        signed=args.signed,
        instance=instance_of(args),
    )
    for message in stale:
        print(message, file=sys.stderr)
    _json({"written": written, **({"stale": len(stale)} if stale else {})})
    if args.signed:
        check_signed(args.signed)


def check_signed(path: str | Path) -> None:
    """Fail on what knock could not sign, once what it signed is recorded: it stays due."""
    problems = standing.from_signed(read_signed(str(path)), [], ts=_now(), run=None)[1]
    for problem in problems:
        print(f"error: {problem}", file=sys.stderr)
    if problems:
        raise Failure(f"{len(problems)} verdict(s) not signed, due again next time")


def plan_replay(
    policy: policies.Policy,
    results_dir: str | Path,
    playbook: Path | None,
    out: Path,
) -> dict:
    """What the images already placed are owed, and the reports to replay the playbook on.

    Writes `<out>/index.json`, and `<out>/<key>/kept.json` for each report: the input of
    `regis evaluate`, which writes `report.json` beside it. An unknown track replays nothing.

    An image with a verdict to sign whose report cannot be relied on is listed too: recorded, it
    reaches the operators, and the next renewal analyzes it at any age.
    """
    store = journal.open_store(results_dir)
    lines = store.read(policy.name)
    owed = []
    if playbook is not None:
        owed = [
            (image, standing.last_report(lines, image.judged))
            for image in standing.to_replay(lines, current_ruleset(playbook))
        ]
    shutil.rmtree(out, ignore_errors=True)  # never an earlier replay's files
    out.mkdir(parents=True)
    kept, decided, images = (
        reports.JudgedReports(store, policy.name),
        results.last_verdicts(lines),
        [],
    )
    replayed = {image.judged for image, _ in owed}
    if playbook is not None:
        # once per judged digest, and once only: recorded, it is in doubt until it is analyzed
        owed += {
            v.image.judged: (v.image, v.decision["report"])
            for v in standing.due(lines)
            if v.image.judged not in replayed
            and not standing.in_doubt(decided.get(v.image.judged))
        }.values()
    for image, cited in owed:
        body, reason = None, None
        try:
            body = kept.read(cited)
        except reports.NoReport as exc:
            reason = exc.reason
        if body is not None and image.judged not in replayed:
            continue  # its verdict only waits for its signature
        key = image.judged.split(":")[-1][:16]
        ref = decided[image.judged].get("ref") or image.destination or ""
        images.append(
            {
                "digest": image.judged,
                "ref": ref,
                "key": key,
                "held": image.judged != image.source,
                "reason": reason,  # why there is no report to replay
            }
        )
        if body is not None:
            (out / key).mkdir()
            (out / key / "kept.json").write_bytes(body)
    (out / "index.json").write_text(json.dumps({"images": images}, ensure_ascii=False))
    missing = sum(bool(i["reason"]) for i in images)
    return {
        "replay": len(images) - missing,
        "missing": missing,
        "due": len(standing.due(lines)),
    }


def replayed_lines(
    policy: policies.Policy,
    results_dir: str | Path,
    playbook: Path,
    replay: Path,
    run: str,
) -> tuple[list[dict], list[str]]:
    """(a decision line per replayed image, its report kept first; the images regis left no
    report on).

    A kept report that is gone or altered is recorded inconclusive (`uske/report-missing`,
    `uske/report-altered`), never accepted.
    A replay that failed is a technical failure: no line, so the next screening tries again.
    """
    store = journal.open_store(results_dir)
    kept = reports.JudgedReports(store, policy.name)
    lines, failed = [], []
    for image in read_json(str(replay / "index.json"))["images"]:
        digest = image["digest"]
        report = replay / image["key"] / "report.json"
        if image["reason"]:
            line = results.ResultLine(
                ts=_now(),
                ref=image["ref"],
                digest=digest,
                state=outcomes.Outcome.INCONCLUSIVE.value,
                ruleset=current_ruleset(playbook),
                reason=image["reason"],
                run=run or None,
                standing=True,
            ).to_dict()
        elif not report.is_file():
            failed.append(digest)
            continue
        else:
            cited = kept.keep(digest, report)
            [line] = classify_lines(
                playbook, image["ref"], digest, report, cited, 0, "", "", "", run,
                replayed=True,
            )  # fmt: skip
            if image["held"]:  # built by knock: judged again, never repaired again
                line.pop("repairable", None)
        lines.append(line)
    return lines, failed


def due_verdicts(
    policy: policies.Policy, results_dir: str | Path, out: Path, renewed: str = ""
) -> dict:
    """Write the verdicts knock has yet to sign as its Rejudgments document, each with its
    report under `evidence/` beside it. One whose report is gone or altered is named, and left out.

    `renewed` names a renewal: the images it could not conclude on are added, each with the verdict it
    already carries, so that knock says which ones left the registry."""
    store = journal.open_store(results_dir)
    kept = reports.JudgedReports(store, policy.name)
    found, missing = [], 0
    lines = store.read(policy.name)
    asked = standing.unanalyzed(lines, renewed) if renewed else []
    for verdict in standing.due(lines) + asked:
        cited = verdict.decision["report"]
        try:
            body = kept.read(cited)
        except reports.NoReport as exc:
            missing += 1
            print(
                f"warning: {policy.name}: {verdict.image.digest}: {cited} cannot be relied on "
                f"({exc.reason}), its verdict cannot be signed",
                file=sys.stderr,
            )
            continue
        relative = Path("evidence") / policy.name / f"{Path(cited).stem}.json"
        target = out.parent / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(body)
        found.append((verdict, relative.as_posix()))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(standing.rejudgments(found), indent=2))
    return {"due": len(found), "missing": missing}


def cmd_replay_plan(args) -> None:
    check_playbooks(args.playbooks)
    policy = _policy(args.policy)
    playbook = playbooks.resolve(policy.track, args.playbooks)
    _json(plan_replay(policy, args.results, playbook, Path(args.out)))


def cmd_replay_record(args) -> None:
    policy = _policy(args.policy)
    playbook = playbooks.resolve(policy.track, args.playbooks)
    if playbook is None:
        raise Failure(f"{policy.name}: track {policy.track!r} names no playbook")
    replay = Path(args.replay)
    lines, failed = replayed_lines(policy, args.results, playbook, replay, args.run_id)
    (replay / "lines.json").write_text(json.dumps(lines, ensure_ascii=False))
    written, stale = record_lines(
        policy,
        args.results,
        replay / "lines.json",
        None,
        None,
        args.run_id,
        _since(args.since),
        instance=instance_of(args),
    )
    for message in stale:
        print(message, file=sys.stderr)
    for digest in failed:
        print(f"error: {digest}: the replay left no report", file=sys.stderr)
    _json({"written": written, "failed": len(failed)})
    if failed:  # the others are recorded: their verdicts are signed all the same
        raise Failure(
            f"{len(failed)} placed image(s) not replayed, due again next time"
        )


def cmd_verdicts(args) -> None:
    _json(
        due_verdicts(_policy(args.policy), args.results, Path(args.out), args.renewed)
    )


def _renewals(args, found: list[policies.Policy]) -> dict:
    """The images to analyze again in this pass, over every policy of `found`."""
    check_playbooks(args.playbooks)
    try:
        before = renewal.before(args.renew_after, datetime.now(UTC))
    except ValueError as exc:
        raise Failure(f"--renew-after: {exc}") from exc
    plan, problems = renewal.plan(
        found, journal.open_store(args.results), Path(args.playbooks), before, args.limit
    )  # fmt: skip
    for problem in problems:
        print(f"warning: {problem}", file=sys.stderr)
    return plan


def _all_policies(directory: str) -> list[policies.Policy]:
    found, errors = policies.load_dir(directory)
    for error in errors:
        print(f"skipped: {error}", file=sys.stderr)
    return found


def cmd_renew_plan(args) -> None:
    _json(_renewals(args, _all_policies(args.policies)))


def cmd_renew_pending(args) -> None:
    policy = _policy(args.policy)
    lines = journal.open_store(args.results).read(policy.name)
    _json(renewal.targets(lines, args.digests.split(",")))


def cmd_renew(args) -> None:
    from uske import screen

    tools = screen.Tools.from_env(os.environ)
    tools.check()
    found = [_policy(args.policy)] if args.policy else _all_policies(args.policies)
    instance = instance_of(args)
    now = datetime.now(UTC)
    plan = _renewals(args, found)
    _json({k: v for k, v in plan.items() if k != "policies"})
    work = Path(args.work) if args.work else Path(tempfile.mkdtemp(prefix="uske-"))
    print(f"work: {work}", file=sys.stderr)
    by_name = {p.name: p for p in found}
    failed = list(plan["unreadable"])
    for item in plan["policies"]:
        summary = screen.renew_policy(
            by_name[item["name"]],
            item["digests"].split(","),
            work,
            args.results,
            Path(args.playbooks),
            # an attempt is told from the one before by its run
            args.run_id or f"renew-{now:%Y%m%dT%H%M%S%fZ}",
            tools,
            os.environ.get("USKE_AFTER_RECORD") or None,
            now.strftime("%Y-%m-%dT%H:%M:%SZ"),
            instance,
        )
        _json(summary)
        if summary["outcome"] != "ok":
            failed.append(item["name"])
    if failed:
        raise Failure(f"renewal failed for: {', '.join(failed)}")


def attach_evidence(
    entries: list[dict],
    digest_key: str,
    policy: policies.Policy,
    lines: list[dict],
    store,
    base: Path,
) -> tuple[list[dict], list[tuple[dict, str]]]:
    """(the entries, each with `evidence.report`, the regis report its digest was judged on;
    the entries with no such report to hand, each with the reason).

    knock signs that report on what it admits, and refuses to admit without it (knock #376). An
    exception is placed, not admitted: it is kept as it is, and knock refuses a report on it. The
    JSON is copied from the store under `base/evidence/`, and named relative to `base`: the
    directory of the document knock reads.
    """
    kept, withheld = [], []
    fetched: dict[str, str] = {}  # digest -> its report's path
    unusable: dict[str, str] = {}  # digest -> why it has none
    judged = reports.JudgedReports(store, policy.name)
    for entry in entries:
        if entry.get("exception"):
            kept.append(entry)
            continue
        digest = entry[digest_key]
        if digest not in fetched and digest not in unusable:
            try:
                body = judged.evidence(lines, digest)
            except reports.NoReport as exc:
                unusable[digest] = exc.reason
            else:
                relative = (
                    Path("evidence") / policy.name / f"{digest.split(':')[-1]}.json"
                )
                target = base / relative
                if not target.resolve().is_relative_to(base.resolve()):
                    raise Failure(f"{target}: outside {base}")
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(body)
                fetched[digest] = relative.as_posix()
        if digest in unusable:
            withheld.append((entry, unusable[digest]))
        else:
            kept.append({**entry, "evidence": {"report": fetched[digest]}})
    return kept, withheld


def _unproven(
    digest: str, ref: str, reason: str, lines: list[dict], run: str, **of: str | None
) -> dict:
    """The line that has `digest` judged again: its report cannot be handed to knock."""
    last = results.last_verdicts(lines).get(digest) or {}
    return results.ResultLine(
        ts=_now(),
        ref=last.get("ref") or ref,
        digest=digest,
        state=outcomes.Outcome.INCONCLUSIVE.value,
        ruleset=last.get("ruleset") or "none",
        reason=reason,
        run=run or None,
        **of,
    ).to_dict()


def _write_lines(path: str | Path | None, lines: list[dict]) -> None:
    if path:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(json.dumps(lines, ensure_ascii=False))


def approve_staged(
    policy: policies.Policy,
    results_dir: str | Path,
    staged: str | Path,
    evidence_base: Path | None = None,
    run: str = "",
    lines_out: str | Path | None = None,
) -> tuple[dict, dict]:
    """The held rebuilds this screening approves, and their count.

    With `evidence_base`, the directory the approved file is written to, each entry hands knock
    the report its held digest was judged on; an entry without one is not promoted. Two lines
    then go to `lines_out`: the held digest's, without which the same image, held again, would
    never be judged again, and its source's, which has the source planned and judged again and
    tells the operators.
    """
    store = journal.open_store(results_dir)
    lines = store.read(policy.name)
    approved = gate.approve_staged(read_staged(str(staged)), policy, lines)
    written: dict[tuple[str, str], list[dict]] = {}
    if evidence_base is not None:
        kept, withheld = attach_evidence(
            approved["entries"], "stagedDigest", policy, lines, store, evidence_base
        )
        approved = {**approved, "entries": kept}
        for entry, reason in withheld:
            held, source = entry["stagedDigest"], entry["sourceDigest"]
            print(
                f"warning: {policy.name}: {held}: no judged report to hand knock "
                f"({reason}): not promoted",
                file=sys.stderr,
            )
            held_ref = f"{entry['staged']}:{entry['tag']}"
            source_ref = f"{entry['source']}:{entry['sourceTag']}"
            written[held, source] = [
                _unproven(held, held_ref, reason, lines, run, source=source),
                _unproven(source, source_ref, reason, lines, run, rebuilt=held),
            ]
    _write_lines(lines_out, [line for pair in written.values() for line in pair])
    return approved, {"approved": len(approved["entries"]), "withheld": len(written)}


# why `gate.approve` withholds an exception: nobody else says it
EXCEPTIONS_WITHHELD = {
    "exception-incomplete": "the journal line names no person or no rationale",
    "exception-staged": "the transform alters the image's behavior, and the exception names the "
    "source, not the image built",
}


def approve_plan(
    policy: policies.Policy,
    results_dir: str | Path,
    plan: str | Path,
    transit: str,
    epoch: str,
    run: str,
    lines_out: str | Path | None = None,
    evidence_base: Path | None = None,
) -> tuple[dict, dict]:
    """The plan minus its refused operations, and its count; the transit lines go to `lines_out`.

    With `evidence_base`, the directory the approved plan is written to, each operation hands
    knock the report its source digest was judged on (`evidence.report`). An operation without
    one is withheld, and its source recorded inconclusive (`uske/report-missing`, or
    `uske/report-altered`): the next screening judges it again, and writes the report.
    """
    store = journal.open_store(results_dir)
    lines = store.read(policy.name)
    approved, discarded, written = gate.approve(
        read_plan(str(plan)),
        policy,
        lines,
        transit,
        epoch=epoch or datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ"),
        ts=_now(),
        run=run or None,
    )
    for cause, why in EXCEPTIONS_WITHHELD.items():
        if discarded.get(cause):
            print(
                f"warning: {policy.name}: {discarded[cause]} exception(s) withheld: {why}",
                file=sys.stderr,
            )
    if evidence_base is not None:
        kept, withheld = attach_evidence(
            approved["operations"], "sourceDigest", policy, lines, store, evidence_base
        )
        approved = {**approved, "operations": kept}
        recorded = {line["digest"] for line in written}
        for op, reason in withheld:
            cause = reason.removeprefix("uske/")
            discarded[cause] = discarded.get(cause, 0) + 1
            if op["sourceDigest"] in recorded:
                continue
            recorded.add(op["sourceDigest"])
            ref = f"{op['source']}:{op['sourceTag']}"
            written.append(_unproven(op["sourceDigest"], ref, reason, lines, run))
    count = {
        "approved": len(approved["operations"]),
        "ordered": gate.ordered(approved),
        "excepted": gate.excepted(approved),
        "staged": gate.staged(approved),
        "discarded": discarded,
    }
    _write_lines(lines_out, written)
    return approved, count


def cmd_approve(args) -> None:
    policy = _policy(args.policy)
    if args.staged:
        approved, count = approve_staged(
            policy,
            args.results,
            args.staged,
            Path(args.out).parent,
            args.run_id,
            args.lines_out,
        )
    else:
        approved, count = approve_plan(
            policy,
            args.results,
            args.plan,
            args.transit,
            args.epoch,
            args.run_id,
            args.lines_out,
            Path(args.out).parent,
        )
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(approved, indent=2))
    _json(count)


def cmd_screen(args) -> None:
    # screen runs this module's decisions: imported here, once both modules exist
    from uske import screen

    tools = screen.Tools.from_env(os.environ)
    tools.check()  # before any step: a missing tool writes nothing
    check_playbooks(args.playbooks)
    if args.policy:
        found = [_policy(args.policy)]
    else:
        found, errors = policies.load_dir(args.policies)
        for error in errors:
            print(f"skipped: {error}", file=sys.stderr)
    work = Path(args.work) if args.work else Path(tempfile.mkdtemp(prefix="uske-"))
    print(f"work: {work}", file=sys.stderr)  # kept: a failed screening is read there
    epoch = args.epoch or datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    # the screening's start: a line written after it wins over this run's
    since = _now()
    instance = "" if args.judge_only else instance_of(args)  # judging writes no line
    failed = []
    with telemetry.session(instance) as meter:
        for policy in found:
            summary = screen.screen_policy(
                policy,
                work,
                args.results,
                Path(args.playbooks),
                args.transit,
                epoch,
                args.run_id,
                tools,
                os.environ.get("USKE_AFTER_RECORD") or None,
                args.judge_only,
                since,
                instance,
            )
            if args.judge_only:
                for line in summary["lines"]:
                    _json(line)
            else:
                _json(summary)
            if summary["outcome"] != "ok":
                failed.append(policy.name)
            elif not args.judge_only:  # a check of a pull request is not a pass
                telemetry.screened(meter, policy.name)
    if failed:
        raise Failure(f"screening failed for: {', '.join(failed)}")


def cmd_screened(args) -> None:
    """The workflow's mark of a successful pass. The policy is judged and placed: never fails."""
    if not telemetry.enabled(os.environ):
        return
    try:
        instance = instance_of(args)
    except Failure as exc:
        print(f"telemetry: off: {exc}", file=sys.stderr)
        return
    with telemetry.session(instance) as meter:
        telemetry.screened(meter, args.policy_name)


SCREEN_EPILOG = """\
environment:
  USKE_REGIS_CMD     the judge's command, split like a POSIX shell and run without one;
                     the arguments are appended. Default: regis, from PATH.
                       USKE_REGIS_CMD="docker run --rm -v $PWD:$PWD regis:1"
  USKE_KNOCK_CMD     the placer's command, likewise. Default: knock, from PATH.
                       USKE_KNOCK_CMD="docker run --rm -v $PWD:$PWD --env-file knock.env knock:1"
  USKE_KNOCK_SIGN_CMD
                     the command that signs re-judgments, with a key that cannot admit an
                     image. No default: without it, none is signed, and a policy that owes one
                     fails once everything else is done.
                       USKE_KNOCK_SIGN_CMD="docker run --rm -v $PWD:$PWD --env-file verdict.env knock:1"
  USKE_AFTER_RECORD  run by `sh -c` after each step that wrote the journal, before the next one,
                     with USKE_POLICY, USKE_RESULTS and USKE_STEP set; a failure stops
                     the policy.
                       USKE_AFTER_RECORD='git -C "$USKE_RESULTS" add -A &&
                         git -C "$USKE_RESULTS" commit -qm "journal($USKE_POLICY): $USKE_STEP"'
  USKE_INSTANCE      the URI naming this installation, unless --instance: the CloudEvents
                     source of every journal line. Not read by --judge-only.
                       USKE_INSTANCE=https://github.com/acme/policies
  OTEL_EXPORTER_OTLP_ENDPOINT
                     an OpenTelemetry collector, told when each policy went through. Needs the
                     extra `otel`. Unset, nothing is sent (docs/reference/telemetry.md).

Paths are handed to the tools as uske sees them: a container mounts them at the same path.
An unreadable policy file under --policies is reported `skipped:` and leaves the exit code as is.
Exit 0 when every policy went through, whatever its verdicts; 1 when one failed.
"""


def _dependency_track() -> dtsync.DependencyTrack:
    url, key = os.environ.get("DT_URL"), os.environ.get("DT_API_KEY")
    if not url or not key:
        raise Failure("DT_URL and DT_API_KEY are required")
    return dtsync.DependencyTrack(url, key)


def _sync(step):
    """Run a dt-sync step; its failures are technical (exit 1)."""
    try:
        step()
    except dtsync.SyncError as exc:
        raise Failure(str(exc)) from exc


def cmd_dt_plan(args) -> None:
    def step():
        fleet = dtsync.placed(read_json(args.audit), args.unverified_registry)
        found, errors = policies.load_dir(args.policies)
        for error in errors:
            print(f"skipped: {error}", file=sys.stderr)
        result = dtsync.plan(
            fleet, {p.name: p for p in found}, _dependency_track().tracked()
        )
        for line in result["report"]:
            print(
                f"report: {line['ref']}: {line['reason']} {line.get('policy', '')}",
                file=sys.stderr,
            )
        _json(result)

    _sync(step)


def _registry_flags() -> list[str]:
    user, password = os.environ.get("HARBOR_USER"), os.environ.get("HARBOR_PASSWORD")
    return (
        ["--registry-username", user, "--registry-password", password] if user else []
    )


def _tags(value: str) -> list[str]:
    """A JSON array (what Argo renders for `{{item.tags}}`) or a comma-separated list."""
    if value.startswith("["):
        try:
            return [str(t) for t in json.loads(value)]
        except json.JSONDecodeError as exc:
            raise Failure(f"--tags: {exc}") from exc
    return [t for t in value.split(",") if t]


def cmd_dt_publish(args) -> None:
    def step():
        ref = f"{args.ref}@{args.digest}"  # what is verified is what is sent
        tags = _tags(args.tags)
        host = args.unverified_registry
        if host is not None and dtsync.registry_host(args.ref) != host:
            raise dtsync.SyncError(f"{ref}: not on --unverified-registry {host}")
        # dt-plan's tag is the flag: a signed image of that host is still verified
        if host is not None and dtsync.UNVERIFIED_TAG in tags:
            bom = dtsync.unverified_bom(ref)
        else:
            bom = dtsync.verified_bom(ref, args.key, _registry_flags())
        item = {
            "project": args.project,
            "version": args.version,
            "digest": args.digest,
            "tags": tags,
            "uuid": args.uuid if args.uuid not in (None, "", "null") else None,
        }
        uuid = _dependency_track().publish(item, bom)
        _json({"ref": ref, "sent": f"{args.project} {args.version}", "uuid": uuid})

    _sync(step)


def _census_journal(results_dir: str) -> census.ReadJournal:
    """Each policy's journal, read strictly; one absent or unreadable is a CensusError."""

    def read(policy: str) -> list[dict]:
        try:
            return decisions.load(results_dir, policy)[0]
        except (decisions.JournalError, journal.JournalError) as exc:
            raise census.CensusError(str(exc)) from exc

    return read


def cmd_census(args) -> None:
    """Count the bypass (objective 2, KR2). Without --oracle-cmd, only the stored bypass."""
    url, user = os.environ.get("HARBOR_URL"), os.environ.get("HARBOR_USER")
    password = os.environ.get("HARBOR_PASSWORD")
    if not url or not user or not password:
        raise Failure("HARBOR_URL, HARBOR_USER and HARBOR_PASSWORD are required")
    known = None
    if args.known_repositories:
        try:
            lines = Path(args.known_repositories).read_text().splitlines()
        except OSError as exc:
            raise Failure(f"{args.known_repositories}: {exc}") from exc
        known = {
            line.strip() for line in lines if line.strip() and not line.startswith("#")
        }
    try:
        fleet = census.walk(
            census.Harbor(url, user, password),
            args.project or None,
            args.skip_project or None,
        )
        suspect = census.suspects(fleet, known)
        # read after the walk: an image placed meanwhile is then in the journal, not in the fleet
        compared = (
            census.unrecorded(fleet, _census_journal(args.results))
            if args.results
            else None
        )
        missing = compared[0] if compared else []
        split = unrecorded_split = None
        if args.oracle_cmd:
            ask = census.command_oracle(args.oracle_cmd, args.oracle_timeout)
            split = census.in_service(suspect, ask, idle_days=args.idle_days)
            unrecorded_split = census.in_service(missing, ask, idle_days=args.idle_days)
        result = census.report(
            fleet,
            suspect,
            split,
            idle_days=args.idle_days,
            known_repositories=known,
            compared=compared,
            unrecorded_split=unrecorded_split,
        )
    except census.CensusError as exc:
        raise Failure(str(exc)) from exc
    for caveat in result["caveats"]:
        print(f"caveat: {caveat}", file=sys.stderr)
    if args.suspects_out:
        Path(args.suspects_out).write_text(
            json.dumps(
                [{**a, "bypass": "unstamped"} for a in suspect]
                + [{**a, "bypass": "unrecorded"} for a in missing],
                ensure_ascii=False,
                indent=2,
            )
        )
    _json(result)


def cmd_dt_retire(args) -> None:
    _sync(lambda: _dependency_track().retire(args.uuid))
    _json({"retired": args.uuid})


def _day(text: str) -> date:
    try:
        return datetime.strptime(text, "%Y-%m-%d").date()
    except ValueError as exc:
        raise argparse.ArgumentTypeError(
            f"expected YYYY-MM-DD (a UTC day), got {text!r}"
        ) from exc


def cmd_decisions(args) -> None:
    try:
        lines, read = decisions.load(args.results, args.policy_name)
    except decisions.JournalError as exc:
        raise Failure(str(exc)) from exc
    for entry in read:
        print(entry, file=sys.stderr)
    # "a, b" means a and b; an empty --state filters nothing
    states = {s.strip() for s in (args.state or "").split(",") if s.strip()} or None
    found = decisions.select(lines, args.image, states, args.since)
    if args.image and not found:
        close = decisions.suggest(lines, args.image)
        hint = (
            f"did you mean: {', '.join(close)}"
            if close
            else "the journal holds full references (docker.io/library/…) or digests"
        )
        print(f"no decision on {args.image}; {hint}", file=sys.stderr)
    if args.format == "json":
        _json(found)
    elif found:
        render = decisions.render_text if args.format == "text" else decisions.render_md
        print(render(found))


def _policy_names(store, wanted: list[str] | None) -> list[str]:
    names = store.names()
    if not wanted:
        return names
    unknown = [n for n in wanted if n not in names]
    if unknown:
        raise Failure(f"no journal for: {', '.join(unknown)}")
    return wanted


def cmd_notify(args) -> None:
    """Send each policy's new journal lines to the sinks; a sink that fails fails nothing."""
    try:
        urls = notify.sinks(args.sink, os.environ.get(notify.ENV_SINKS))
    except notify.ConfigError as exc:
        raise Failure(str(exc)) from exc
    if not urls:
        print(
            f"no sink: set --sink or {notify.ENV_SINKS}; nothing sent", file=sys.stderr
        )
        _json([])
        return
    store = journal.open_store(args.results)
    post = notify.http_post(os.environ.get(notify.ENV_TOKEN) or None)
    report = []
    for name in _policy_names(store, args.policy_name):
        for d in notify.deliver(store, name, urls, post):
            for note in d.notes:
                print(f"{name}: {d.sink}: {note}", file=sys.stderr)
            if (
                d.error
            ):  # reported, never an exit code: the next screening sends them again
                print(
                    f"{name}: {d.sink}: {d.error}; {d.pending} line(s) kept for the next screening",
                    file=sys.stderr,
                )
            report.append({"policy": name, **d.as_dict()})
    _json(report)


def _github_adapter(args) -> github_issues.GitHubIssues:
    token = os.environ.get("GITHUB_TOKEN")
    if not token:
        raise Failure(
            "GITHUB_TOKEN is required: a token with issues: write, never more"
        )
    try:
        config = github_issues.load_config(args.config)
    except github_issues.AdapterError as exc:
        raise Failure(str(exc)) from exc
    api = os.environ.get("GITHUB_API_URL") or github_issues.API
    return github_issues.GitHubIssues(config, github_issues.http_request(token, api))


def _address(text: str) -> tuple[str, int]:
    host, _, port = text.rpartition(":")
    try:
        return host or "0.0.0.0", int(port)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"expected [host]:port, got {text!r}") from exc


def cmd_adapt_github(args) -> None:
    adapter = _github_adapter(args)
    if args.listen:
        from uske import receive

        def handle(received: list[dict]) -> list[dict]:
            try:
                checked = [github_issues.check(e) for e in received]
            except github_issues.AdapterError as exc:
                raise receive.Rejected(str(exc)) from exc
            return adapter.apply(checked)

        token = os.environ.get("USKE_ADAPTER_TOKEN") or None
        httpd = receive.server(args.listen, handle, token, github_issues.AdapterError)
        print(
            f"listening on {args.listen[0]}:{httpd.server_address[1]}", file=sys.stderr
        )
        httpd.serve_forever()  # pragma: no cover - stopped by a signal
        return  # pragma: no cover
    # Replay: every line of the journal, no cursor. The issue keeps the time of the last event
    # it took on each image, so lines it already took change nothing.
    store = journal.open_store(args.results)
    changes = []
    for name in _policy_names(store, args.policy_name):
        lines = [json.loads(text) for _, _, text in store.raw(name)]
        try:
            changes += adapter.apply(lines)
        except github_issues.AdapterError as exc:
            raise Failure(f"{name}: {exc}") from exc
    _json(changes)


ADAPT_EPILOG = """\
environment:
  GITHUB_TOKEN        a GitHub App installation token or a token with issues: write on the
                      configured repositories, never more
  GITHUB_API_URL      the API of a GitHub Enterprise Server; default https://api.github.com
  USKE_ADAPTER_TOKEN  with --listen: the bearer token notify must send (USKE_NOTIFY_TOKEN)

configuration (YAML):
  default_repository: acme/policies          # for an owner not listed
  repositories:                              # Backstage entity ref of an owner -> owner/name
    group:default/team-a: acme/team-a
  operators_repository: acme/uske-operations  # what only the operators fix; default above
  inconclusive_after: 2                      # screenings in a row before it is listed
  reports_url: https://github.com/acme/policies/blob/uske-journal   # optional
"""


def _positive(text: str) -> int:
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError("must be 1 or more")
    return value


def _renewal_flags(s: argparse.ArgumentParser) -> None:
    s.add_argument("--playbooks", required=True)
    s.add_argument("--results", required=True)
    s.add_argument(
        "--renew-after",
        required=True,
        metavar="AGE",
        help="the age of an analysis from which the image is analyzed again, such as 20d or 12h; "
        "set it below the age the verdict's readers tolerate (knock verify --max-age: 7d)",
    )
    s.add_argument(
        "--limit",
        type=_positive,
        default=50,
        help="analyses in this pass, all policies together (default: 50)",
    )


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="uske", description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="command", required=True)

    s = sub.add_parser("list", help="policies to process this screening")
    s.add_argument("--policies", required=True)
    s.add_argument(
        "--playbooks",
        help="checked before anything is listed: a failure here judges nothing",
    )
    s.set_defaults(run=cmd_list)

    s = sub.add_parser(
        "import", help="pour the hand-written journal lines into the journal"
    )
    s.add_argument(
        "--policies", help="where the hand-written lines are (not with --from-results)"
    )
    s.add_argument("--results", required=True)
    s.add_argument(
        "--run",
        dest="run_id",
        help="the screening that imports (unused by --from-results)",
    )
    s.add_argument(
        "--from-results",
        help="a store (directory or s3://) to copy whole into --results, lines verbatim "
        "and reports included; the way back for a rollback",
    )
    s.add_argument(
        "--instance",
        help="the URI naming this uske installation, the source of every journal line "
        "(default: $USKE_INSTANCE)",
    )
    s.set_defaults(run=cmd_import)

    s = sub.add_parser("prepare", help="the policy handed to knock, with admit: true")
    s.add_argument("--policy", required=True)
    s.add_argument("--out", required=True)
    s.set_defaults(run=cmd_prepare)

    s = sub.add_parser("pending", help="the plan's digests still owed a decision")
    s.add_argument("--policy", required=True)
    source = s.add_mutually_exclusive_group(required=True)
    source.add_argument("--plan", help="knock's ReconcilePlan (reconcile --plan-out)")
    source.add_argument(
        "--staged",
        help="knock's StagedRebuilds (reconcile --staged-out); a missing file means nothing was held",
    )
    s.add_argument(
        "--playbooks",
        required=True,
        help="a decision taken under another playbook than the track's is owed again",
    )
    s.add_argument("--results", required=True)
    s.set_defaults(run=cmd_pending)

    s = sub.add_parser("resolve", help="the playbook for the policy's track")
    s.add_argument("--policy", required=True)
    s.add_argument("--playbooks", default="playbooks")
    s.set_defaults(run=cmd_resolve)

    s = sub.add_parser("classify", help="one regis report -> one result line")
    s.add_argument("--playbook", help="absent when the track is unknown")
    s.add_argument("--ref", required=True)
    s.add_argument("--digest", required=True)
    s.add_argument("--report", help="the regis report read to judge")
    s.add_argument(
        "--keep-reports",
        default="",
        help="a directory where the report is kept, for `record --reports`: under reports/, "
        "named after its content, as the line cites it. Needs --policy",
    )
    s.add_argument("--policy", help="the policy the report is kept for")
    s.add_argument("--regis-exit", type=int, default=0)
    s.add_argument(
        "--source-ref",
        default="",
        help="for a held image: the source it was built from",
    )
    s.add_argument(
        "--source-digest", default="", help="for a held image: that source's digest"
    )
    s.add_argument(
        "--epoch",
        default="",
        help="for a held image: the remediation order it was built under",
    )
    s.add_argument(
        "--transform-version",
        default="",
        help="for a held image: the transform version it was built under",
    )
    s.add_argument(
        "--run",
        dest="run_id",  # `run` is the subcommand's handler
        default="",
        help="the screening that judged: an id, or its URL (SDR-0018)",
    )
    s.add_argument(
        "--standing-source",
        default="",
        help="the image is already placed, and was analyzed again: the source digest it was "
        "built from",
    )
    s.set_defaults(run=cmd_classify)

    s = sub.add_parser("record", help="append this screening's lines")
    s.add_argument("--policy", required=True)
    s.add_argument("--results", required=True)
    s.add_argument(
        "--instance",
        help="the URI naming this uske installation, the source of every journal line "
        "(default: $USKE_INSTANCE)",
    )
    s.add_argument(
        "--lines",
        default="",
        help="JSON file (a line or a list), or a directory of them",
    )
    s.add_argument(
        "--applied",
        default="",
        help="knock's AppliedOperations (reconcile --applied-out): placements, and the orders "
        "knock withheld; a missing file means knock applied nothing",
    )
    s.add_argument(
        "--promoted",
        default="",
        help="the StagedRebuilds `knock promote` placed, once it succeeded: a placement line "
        "per source, naming the promoted digest",
    )
    s.add_argument(
        "--signed",
        default="",
        help="knock's SignedVerdicts (sign-verdicts --out): a line per verdict signed on a "
        "placed image, or per image the registry no longer holds; exits 1 once they are "
        "recorded when knock refused or failed one",
    )
    s.add_argument("--run", dest="run_id", default="", help="the screening that writes")
    s.add_argument(
        "--since",
        default="",
        help="the run's start, as the epoch the parent sets (%%Y%%m%%dT%%H%%M%%SZ)",
    )
    s.add_argument(
        "--reports",
        default="",
        help="the directory `classify --keep-reports` wrote: the policy's reports are copied to "
        "the results before the lines, unless already there",
    )
    s.set_defaults(run=cmd_record)

    s = sub.add_parser(
        "replay-plan",
        help="the placed images decided under another playbook, and their kept reports",
    )
    s.add_argument("--policy", required=True)
    s.add_argument("--playbooks", required=True)
    s.add_argument("--results", required=True)
    s.add_argument(
        "--out",
        required=True,
        help="directory, emptied first: index.json, and <key>/kept.json for `regis evaluate`, "
        "which writes <key>/report.json",
    )
    s.set_defaults(run=cmd_replay_plan)

    s = sub.add_parser(
        "replay-record", help="one line per placed image the playbook was replayed on"
    )
    s.add_argument("--policy", required=True)
    s.add_argument("--playbooks", required=True)
    s.add_argument("--results", required=True)
    s.add_argument("--replay", required=True, help="the directory of `replay-plan`")
    s.add_argument("--instance", help="as for `record`")
    s.add_argument("--run", dest="run_id", default="", help="as for `record`")
    s.add_argument("--since", default="", help="as for `record`")
    s.set_defaults(run=cmd_replay_record)

    s = sub.add_parser(
        "verdicts",
        help="the verdicts due on placed images, for `knock sign-verdicts --rejudgments`",
    )
    s.add_argument("--policy", required=True)
    s.add_argument("--results", required=True)
    s.add_argument("--out", required=True)
    s.add_argument(
        "--renewed",
        default="",
        metavar="RUN",
        help="after the renewal RUN: also ask about the images it could not conclude on, which may "
        "have left the registry",
    )
    s.set_defaults(run=cmd_verdicts)

    s = sub.add_parser(
        "renew-plan",
        help="the placed images to analyze again before their verdict is too old, over all policies",
    )
    s.add_argument("--policies", required=True)
    _renewal_flags(s)
    s.set_defaults(run=cmd_renew_plan)

    s = sub.add_parser(
        "renew-pending", help="what regis analyzes for one policy of `renew-plan`"
    )
    s.add_argument("--policy", required=True)
    s.add_argument("--results", required=True)
    s.add_argument("--digests", required=True, help="as `renew-plan` gives them")
    s.set_defaults(run=cmd_renew_pending)

    s = sub.add_parser(
        "screened",
        help="tell the OpenTelemetry collector that a policy's pass succeeded; without an "
        "endpoint, do nothing. Never fails",
    )
    s.add_argument("--policy-name", required=True)
    s.add_argument("--instance", help="as for `record`")
    s.set_defaults(run=cmd_screened)

    s = sub.add_parser(
        "renew",
        help="a whole renewal in one command: analyze the oldest placed images again, record, "
        "have knock sign",
        epilog="The environment of `uske screen` applies: USKE_REGIS_CMD, USKE_KNOCK_CMD, "
        "USKE_KNOCK_SIGN_CMD, USKE_AFTER_RECORD and USKE_INSTANCE.",
    )
    which = s.add_mutually_exclusive_group(required=True)
    which.add_argument("--policies", help="a directory: every policy")
    which.add_argument("--policy", help="one policy file")
    _renewal_flags(s)
    s.add_argument("--instance", help="as for `record`")
    s.add_argument("--work", default="", help="as for `screen`")
    s.add_argument(
        "--run", dest="run_id", default="",
        help="the renewal that writes, another one each time (default: renew-<now>)",
    )  # fmt: skip
    s.set_defaults(run=cmd_renew)

    s = sub.add_parser(
        "approve", help="the plan minus refused operations, for knock --apply-plan"
    )
    s.add_argument("--policy", required=True)
    source = s.add_mutually_exclusive_group(required=True)
    source.add_argument("--plan", help="knock's ReconcilePlan (reconcile --plan-out)")
    source.add_argument(
        "--staged",
        help="knock's StagedRebuilds (reconcile --staged-out); a missing file means nothing was held",
    )
    s.add_argument("--results", required=True)
    s.add_argument("--out", required=True)
    s.add_argument(
        "--transit",
        help="name of the registry remediated images are held in; trusted, not checked. Without "
        "it, no source to repair is approved: each is recorded inconclusive (uske/no-transit)",
    )
    s.add_argument(
        "--epoch",
        default="",
        help="the remediation orders' epoch: the screening's start, UTC, YYYYMMDDTHHMMSSZ "
        "(default: now)",
    )
    s.add_argument(
        "--lines-out",
        default="",
        help="where to write the journal lines this decision calls for "
        "(uske/no-transit, uske/report-missing, uske/report-altered)",
    )
    s.add_argument(
        "--run", dest="run_id", default="", help="the screening that decides"
    )
    s.set_defaults(run=cmd_approve)

    s = sub.add_parser(
        "screen",
        help="a whole screening in one command: plan, judge, record, place, per policy",
        epilog=SCREEN_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    which = s.add_mutually_exclusive_group(required=True)
    which.add_argument(
        "--policies", help="a directory: every policy, in `uske list` order"
    )
    which.add_argument("--policy", help="one policy file")
    s.add_argument("--playbooks", default="playbooks")
    s.add_argument("--results", required=True, help="where the journals are")
    s.add_argument(
        "--instance",
        help="the URI naming this uske installation, the source of every journal line "
        "(default: $USKE_INSTANCE)",
    )
    s.add_argument(
        "--work",
        default="",
        help="where plans, reports and lines are written (default: a new temporary "
        "directory, named on stderr and kept)",
    )
    s.add_argument(
        "--transit",
        help="name of the registry remediated images are held in; without it, no source to "
        "repair is ordered (uske/no-transit)",
    )
    s.add_argument(
        "--epoch",
        default="",
        help="the remediation orders' epoch, UTC, YYYYMMDDTHHMMSSZ (default: now)",
    )
    s.add_argument(
        "--run", dest="run_id", default="", help="the screening that writes (SDR-0018)"
    )
    s.add_argument(
        "--judge-only",
        action="store_true",
        help="plan and judge only: print the verdict lines, record and place nothing",
    )
    s.set_defaults(run=cmd_screen)

    s = sub.add_parser(
        "dt-plan",
        help="the placed fleet vs Dependency-Track: what to send, what to retire",
    )
    s.add_argument("--audit", required=True, help="knock audit --signed --sbom, JSON")
    s.add_argument("--policies", required=True)
    s.add_argument(
        "--unverified-registry",
        metavar="HOST",
        help="also keep the unsigned images of this registry host, tagged "
        f"{dtsync.UNVERIFIED_TAG}",
    )
    s.set_defaults(run=cmd_dt_plan)

    s = sub.add_parser(
        "dt-publish", help="verify an image's CycloneDX attestation, then send it"
    )
    s.add_argument("--ref", required=True, help="host/repository, without tag")
    s.add_argument("--digest", required=True)
    s.add_argument("--project", required=True)
    s.add_argument("--version", required=True)
    s.add_argument("--tags", default="", help="a JSON array or comma-separated")
    s.add_argument("--uuid", help="the version already in Dependency-Track, if any")
    s.add_argument("--key", default="/keys/cosign.pub", help="knock's public key")
    s.add_argument(
        "--unverified-registry",
        metavar="HOST",
        help="for an item dt-plan flagged unverified on this registry host: read the raw "
        "CycloneDX referrer with regctl, without verifying it",
    )
    s.set_defaults(run=cmd_dt_publish)

    s = sub.add_parser(
        "dt-retire", help="make a version whose image left the registry inactive"
    )
    s.add_argument("--uuid", required=True)
    s.set_defaults(run=cmd_dt_retire)

    s = sub.add_parser(
        "census",
        help="count the bypass: enumerate Harbor, subtract the admitted, ask the oracle",
    )
    s.add_argument(
        "--project",
        action="append",
        help="restrict to these Harbor projects (repeatable)",
    )
    s.add_argument(
        "--skip-project",
        action="append",
        help="leave this Harbor project out (repeatable): knock's transit, where rebuilds "
        "wait to be promoted",
    )
    s.add_argument(
        "--known-repositories",
        help="file of project/repo the existing chain owns, one per line (D-26, IF-08)",
    )
    s.add_argument(
        "--oracle-cmd",
        help="the usage-oracle command; without it, only the stored bypass is reported",
    )
    s.add_argument("--oracle-timeout", type=int, default=30)
    s.add_argument(
        "--idle-days",
        type=int,
        default=census.HOUSE_IDLE_DAYS,
        help="the in-service window, in days (the house retention uses 15)",
    )
    s.add_argument(
        "--suspects-out",
        help="write the suspect artifacts here, to name the teams; `bypass` says which kind: "
        "unstamped or unrecorded",
    )
    s.add_argument(
        "--results",
        help="where the journals live, a directory or s3://<bucket>/<prefix>; without it, the "
        "images knock placed without uske are not counted",
    )
    s.set_defaults(run=cmd_census)
    s = sub.add_parser(
        "decisions",
        help="read the journal for a person: which decisions, on which image, why",
    )
    s.add_argument(
        "image", nargs="?", help="a full reference, a digest, or <repository>@sha256:…"
    )
    s.add_argument(
        "--results",
        required=True,
        help="the directory or S3 prefix where the journals live",
    )
    s.add_argument(
        "--policy-name", help="a policy's metadata.name: read its journal only"
    )
    s.add_argument(
        "--state",
        help="comma-separated, any state (e.g. placed-by-exception,abandoned)",
    )
    s.add_argument("--since", type=_day, help="YYYY-MM-DD, a UTC day, inclusive")
    s.add_argument("--format", choices=("json", "text", "md"), default="json")
    s.set_defaults(run=cmd_decisions)

    s = sub.add_parser(
        "notify",
        help="send the journal lines each sink has not accepted yet, as CloudEvents",
        epilog=f"environment:\n  {notify.ENV_SINKS}  the sinks, unless --sink; none, nothing is sent\n"
        f"  {notify.ENV_TOKEN}  sent as a bearer token to every sink\n"
        "A sink that fails is reported and exits 0: the next screening sends its lines again.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    s.add_argument(
        "--results", required=True, help="the directory or S3 prefix of the journals"
    )
    s.add_argument(
        "--policy-name",
        action="append",
        help="a policy's metadata.name (repeatable); default all",
    )
    s.add_argument("--sink", action="append", help="an http(s) URL (repeatable)")
    s.set_defaults(run=cmd_notify)

    s = sub.add_parser(
        "adapt", help="the adapters that carry journal events to other tools"
    )
    adapters = s.add_subparsers(dest="adapter", required=True)
    a = adapters.add_parser(
        "github",
        help="one GitHub issue per owner and policy, listing what is blocked for them",
        epilog=ADAPT_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    a.add_argument("--config", required=True, help="the adapter's YAML configuration")
    mode = a.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--listen", type=_address, help="[host]:port: receive the events notify posts"
    )
    mode.add_argument(
        "--results", help="read the journals instead, every line, no cursor"
    )
    a.add_argument("--policy-name", action="append", help="with --results (repeatable)")
    a.set_defaults(run=cmd_adapt_github)
    return p


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        args.run(args)
    except (Failure, journal.JournalError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0
