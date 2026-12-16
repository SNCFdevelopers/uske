## Context

`extra-screen.yml` clones the journal branch under `$RUNNER_TEMP/uske-results`, and its hook
(`USKE_AFTER_RECORD`) commits and pushes `<name>.jsonl` after each journal write. Reports went to
a run artifact only, which a re-run deletes (RISK-13).

## Goals / Non-Goals

**Goals:** a report a pushed line cites stays reachable as long as the line; re-running a failed
job is safe.

**Non-Goals:** the cluster mode, whose reports already live under the S3 prefix (SDR-0025); any
change to the workflow's inputs.

## Decisions

- Reports are committed in the same commit as the line that cites them, not on a branch of their
  own: one push per step, so a line never arrives without its report (ADR 0030).
- `git add -f`, so a branch created by `v0.11.0`, whose `.gitignore` excludes `reports/`, gets
  them too, without the workflow rewriting that file.
- The artifact lists only the files newer than a marker touched after the clone: without it, each
  run would re-upload every report of the branch.

## Risks / Trade-offs

- The branch grows with each new digest judged. Reports are small (8 to 131 kB compressed per run
  on the bench).
- A committed report cannot be erased without rewriting the branch. `regis` keeps only the
  redacted form of a secret.
