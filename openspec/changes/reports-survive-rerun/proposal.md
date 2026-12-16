---
summary: >-
  The journal hook commits each policy's reports with its journal, so a re-run of the screen job no longer loses the reports its journal lines cite.
---

# Proposal: cited reports survive a re-run of the job

Follow-up of the change `screen-workflow-followups`, which recorded RISK-13 without fixing it.
Quality goal: **Contestability** (rank 2).

## Why

On GitHub Actions, re-running the `screen` job of `extra-screen.yml` deletes the artifact
`uske-reports-<name>` of the earlier attempt, whatever its name (probes of 2026-10-17, runs
39026356045 and 39026418538). The journal lines that attempt pushed still cite those reports: they
keep state, playbook and reason, but lose the report. The guide tells users to start a new run
instead. The artifact also expires after 90 days at most, and the repositories are now public.

## What Changes

- **The journal hook commits the policy's reports** with its journal: `git add -f` on
  `<name>.jsonl` and `reports/<name>/`. `uske` copies a report before it writes the line that
  cites it, so the commit of the line carries its report. The final push goes through the same
  hook.
- **The artifact only takes this run's reports**: the clone now holds the committed reports. A
  marker touched after the clone (`.git/uske-cloned`) bounds `find -newer`.
- **The branch is created by an empty commit**, without a `.gitignore`. A branch created by
  `v0.11.0` keeps its own, which `-f` bypasses.
- The artifact and the `report-retention-days` input stay, as a copy: removing them would break
  the callers of `v0.11.0`.
- **Docs**: the guide says where to read a report on the branch and drops "start a new run instead
  of re-running"; the reference and arc42 (sections 7, 9 and 11, RISK-13 closed) follow.

The options weighed are in [ADR 0030](../../../docs/adr/local/0030-reports-on-the-journal-branch.md).

## Capabilities

### Modified Capabilities

- `github-screening-workflow`: *The journal lives on a dedicated branch of the calling repository*
  (created empty), *The journal is pushed before the next placement, and again at the end* (with
  its reports), and *The reports go into an archive attached to the run*, renamed *The cited reports
  are committed with the line that cites them*. The delta is in English, like the spec it amends.

## Impact

`.github/workflows/extra-screen.yml`, `tests/test_screen_workflow.py`,
`docs/how-to/screen-from-github.md`, `docs/reference/screen-workflow.md`, arc42 sections 7, 9 and
11, ADR 0030. No change to `uske` itself, and none to the workflow's inputs or outputs.

The change `screen-workflow-followups` modifies the same requirement on the branch and is not yet
archived: archive it first.
