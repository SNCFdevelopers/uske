---
adr: "0030"
slug: reports-on-the-journal-branch
title: Off the cluster, the reports a journal line cites live on the journal branch
status: accepted
date: 2026-12-16
authors: [Tristan Rivoallan]
supersedes: []
---

# Off the cluster, the reports a journal line cites live on the journal branch

## Status

Accepted. Option A, ruled by Tristan Rivoallan on 2026-10-17 and recorded here once the
repository moved to the ontrack-engineering track. It amends one point of
[SDR-0023](SDR-0023-workflow-github.md), "the reports go into a run artifact", which stays in
force for everything else.

## Context

On GitHub Actions, re-running the `screen` job of `extra-screen.yml` deletes the reports artifact
of the earlier attempt, whatever its name (probes of 2026-10-17, runs 39026356045 and
39026418538). The journal lines that attempt pushed still cite those reports (RISK-13). The
artifact also expires after 90 days at most on a public repository.

`uske` copies a report under `reports/<policy>/<digest>/` before it writes the line that cites it,
and never rewrites a report. A digest already decided is not judged again, so reports grow with
new digests, not with runs.

## Decision

We will commit the policy's reports with its journal on the journal branch. The journal hook
adds `reports/<policy>/` with `<policy>.jsonl` (`git add -f`), so the commit of a line carries its
report.

- The branch is created by an empty commit, without a `.gitignore`. A branch created by `v0.11.0`
  keeps its own, which `-f` bypasses.
- The run artifact and `report-retention-days` stay, as a copy of the reports this run wrote:
  removing them would break the callers of `v0.11.0`.

## Consequences

### Positive

- A cited report lives as long as its line, and the branch history shows any deletion.
- Re-running a failed job is safe again, and the 90-day limit no longer applies to the branch.

### Negative

- The branch grows with each new digest judged, which had ruled this option out in the change
  `github-action` (D5).
- A committed report cannot be erased without rewriting the branch. `regis` keeps only the redacted
  form of a secret it finds; a public repository publishes its reports with its journal.

## Alternatives Considered

- **A branch for reports only.** Rejected: two pushes per step, so a line can arrive without its
  report.
- **An OCI package or a release asset.** Rejected: deletable with no trace in the repository.
- **Refusing a re-run** (`github.run_attempt > 1` fails the job). Rejected: a failed run could no
  longer be re-run from the interface.
- **Accepting the risk.** Rejected: Contestability ranks above the size of the repository.
