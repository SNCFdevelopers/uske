# Plan: screen-workflow-followups

**Branch:** `feat/screen-workflow-followups`, from `origin/main` (731c9e5). Commit
messages have no scope (SDR-0017). Each task: test first in
`tests/test_screen_workflow.py`, then `make lint` and `make test` green.

## Documentation plan

| Path | Quadrant | Action |
| --- | --- | --- |
| `docs/reference/screen-workflow.md` | reference | archive name, `cosign-key` proven |
| `docs/how-to/screen-from-github.md` | how-to | archive per attempt, `results/` free on the caller's side |
| `docs/architecture/arc42.md` | explanation | section 7 (cache), section 11 (`RISK-11`, `uske`'s dependencies) |

## Tasks

- [x] 1. Re-run the `screen` job of a green bench run, and note whether the upload conflicts.
      Re-run of run 39025651106: green, but no proof (no digest due, no archive).
      Probe on the PR (runs 39026356045, 39026418538): no conflict; the re-run deletes
      attempt 1's archive, fixed or suffixed name (`RISK-13`).
- [x] 2. `RESULTS` under `$RUNNER_TEMP/uske-results`; the final step reads `$RESULTS`.
- [x] 3. `actions/cache/restore` and `actions/cache/save` (on a cache miss), at the same SHA.
- [x] 4. No suffix: no conflict, and it would keep nothing. `RISK-13` and the guide.
- [x] 5. Record that `uske`'s dependencies are not pinned (arc42, section 11).
- [x] 6. Remove `examples/github/playbooks/admission/`; test: only track files.
- [x] 7. Bench: `signer` input, `BENCH_COSIGN_KEY` and `BENCH_COSIGN_PASSWORD` secrets (Tristan's
      agreement, 2026-10-17), then a run in `key`; close or amend `RISK-11`. Run 39026824035, on
      a temporary policy with a new destination (`uske-example/alpine-repaired-key`): repaired,
      promoted, signed with a key, with no Rekor entry. `RISK-11` closed.
- [ ] 8. Docs, then green PR.
