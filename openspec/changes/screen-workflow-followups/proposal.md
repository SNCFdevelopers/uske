---
summary: >-
  Close the six follow-ups of the reusable workflow's final review: key mode on the bench, results outside the workspace, the grype cache, artifact names, pinned dependencies and an unread playbook.
---

# Proposal: the follow-ups of the reusable workflow's final review

Follow-ups of the `github-action` change (archived on 2026-10-17), raised by its final review. Quality
goals: **Contestability** (rank 2) for points 2 and 4, **Operability** (rank 3) for the
others.

## Why

The `extra-screen.yml` workflow is merged (trivoallan/uske#59) and proven on the bench in keyless
mode. The final review judged it ready, leaving six points:

1. Key mode (`cosign-key`, `cosign-password`) never ran end to end (`RISK-11`).
2. `RESULTS` is `$GITHUB_WORKSPACE/results`: a calling repository that tracks a
   `results/` directory makes the clone of the journal branch fail, before any screening.
3. `actions/cache` saves the grype database only at the end of a successful job: a failed screening
   makes the next run download it again (about 530 MB).
4. When a job is re-run, `upload-artifact` (v4 and later) refuses an archive name already taken in the
   run. The name carries only the policy.
5. `uv tool install git+…` does not honour `uv.lock`: `uske`'s transitive dependencies are not
   pinned.
6. `examples/github/playbooks/admission/playbook.yaml` is read by nothing: `uske` reads only the
   files at the root of the playbooks directory.

## What Changes

- **Bench in key mode**: `extra-screen-example.yml` gains a `signer` input (`keyless` by
  default, or `key`); in `key`, it passes the `BENCH_COSIGN_KEY` and
  `BENCH_COSIGN_PASSWORD` secrets, a throwaway key. A `workflow_dispatch` run in `key` proves `RISK-11`.
- **Results outside the workspace**: `RESULTS` is `$RUNNER_TEMP/uske-results`. Only
  `--work` is mounted in the containers; `RESULTS` was not and still is not.
- **Grype cache saved early**: `actions/cache/restore`, then `actions/cache/save` right after
  filling it, on a cache miss only. The database is saved before the screening, so even
  if the job fails afterwards.
- **Archive on re-run**: checked by a probe on the PR (2026-10-17). Re-running a job collides with
  no name, but **deletes the previous attempt's archive**, whatever its name: a
  `run_attempt` suffix does not keep it. So the name does not change. The loss of the reports cited by
  the re-run attempt is recorded (`RISK-13`), and the guide says to start a new run rather
  than re-run a job that judged. Keeping the reports outside the run's archive is a follow-up.
- **`uske`'s dependencies**: accepted and recorded. `uske` has one dependency, `pyyaml>=6.0.2`,
  with no dependency of its own; pinning it would require rebuilding `uv.lock` on the caller's side for a
  single package.
- **Example**: `examples/github/playbooks/admission/` is removed; a test checks that the
  directory holds only track files.

## Impact

- `.github/workflows/extra-screen.yml`, `.github/workflows/extra-screen-example.yml`,
  `tests/test_screen_workflow.py`, `examples/github/playbooks/`.
- Docs: `docs/how-to/screen-from-github.md`, `docs/reference/screen-workflow.md`,
  `docs/architecture/arc42.md` (sections 7 and 11).
- Public interface: nothing changes, neither input nor archive name.
- `uske` repository secrets: two bench secrets, created with Tristan's agreement.
