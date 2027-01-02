# Architecture Decisions

## Overview

The architecture decisions of this repository live in [`docs/adr/`](../../adr/), one per file. This
section is their **log**: it points to them, and copies neither their context nor their values.

**Since 2026-12-12 the conventions come from the ontrack-engineering track**
([*Architecture Constraints*](02-constraints.md)): its 28 ADRs are in
[`docs/adr/ontrack-engineering/`](../../adr/ontrack-engineering/), each ruled for `uske`, in
Nygard's format and in English. The decisions specific to `uske` live in
[`docs/adr/local/`](../../adr/local/). The older ones there are the `SDR-nnnn` of the former
`surdesrails` method, in MADR format and in French; they are frozen, and the track's ADRs supersede
the ones that ruled the same conventions. A new decision of `uske` is a `local/ADR-nnnn`, written
when a choice is expensive to undo, touches several blocks, arbitrates between two quality goals,
or constrains the following changes.

**The SDR numbering has gaps.** `SDR-0012` to `SDR-0015` were never written in this repository, and
`SDR-0013` was withdrawn on 2026-10-16. A gap therefore signals **no lost decision**.

**An `accepted` ADR is not corrected**: its body is frozen
([ADR-0001](../../adr/ontrack-engineering/ADR-0001-record-architecture-decisions.md), rule 4). To
go back on a decision, a new ADR names it in its `supersedes:`; the old one stays in the directory,
which is a log and not the list of what is in force.

## Decision Log

### Decisions of `uske`

| ID | Decision | Status | Date | Quality goal served | Does the repository conform? |
|----|----------|--------|------|---------------------|------------------------------|
| [SDR-0001](../../adr/local/SDR-0001-record-architecture-decisions.md) | How decisions are recorded | accepted — superseded by ADR-0001 | 2026-08-29 | Contestability | not applicable — superseded |
| [SDR-0002](../../adr/local/SDR-0002-localization.md) | Language of each medium | accepted — superseded by SDR-0020 | 2026-09-20 | Operability | not applicable — superseded |
| [SDR-0003](../../adr/local/SDR-0003-architecture.md) | Architecture pattern, and where this document lives | accepted — superseded by ADR-0003 | 2026-09-20 | Safety, Operability | not applicable — superseded |
| [SDR-0004](../../adr/local/SDR-0004-languages.md) | Main programming language | accepted — superseded by ADR-0004 | 2026-09-20 | Operability | not applicable — superseded |
| [SDR-0005](../../adr/local/SDR-0005-validation.md) | Validation at the boundaries and of data files | accepted — superseded by ADR-0005 | 2026-09-20 | Safety, against Thinness | not applicable — superseded |
| [SDR-0006](../../adr/local/SDR-0006-commits.md) | Commit scopes, and what enforces the format | accepted — superseded by SDR-0017 | 2026-09-20 | Contestability | not applicable — superseded |
| [SDR-0007](../../adr/local/SDR-0007-tests.md) | Coverage threshold | accepted — superseded by ADR-0007 | 2026-09-20 | Safety | not applicable — superseded |
| [SDR-0008](../../adr/local/SDR-0008-documentation.md) | Documentation tool, root and audience | accepted — superseded by SDR-0019 | 2026-09-20 | Thinness | not applicable — superseded |
| [SDR-0009](../../adr/local/SDR-0009-branching.md) | Branching and merge model | accepted — superseded by ADR-0009 | 2026-09-20 | Contestability, Operability | not applicable — superseded |
| [SDR-0010](../../adr/local/SDR-0010-forge-and-ci.md) | Forge, CI pipeline, and what a red build blocks | accepted — superseded by SDR-0017 | 2026-09-20 | Operability | not applicable — superseded |
| [SDR-0011](../../adr/local/SDR-0011-delivery.md) | Environments served, and what produces a release | accepted — superseded by ADR-0012 | 2026-09-20 | Contestability | not applicable — superseded |
| [SDR-0016](../../adr/local/SDR-0016-journal-et-transit.md) | Journal vocabulary for a rebuild, and mandatory transit | accepted | 2026-10-10 | Safety, Contestability | yes — first decision specific to `uske` |
| [SDR-0017](../../adr/local/SDR-0017-socle-commun.md) | Common foundation: title format enforced by CI, blocking CI | accepted — superseded by ADR-0006, ADR-0011, SDR-0026 | 2026-10-16 | Contestability, Operability | not applicable — superseded |
| [SDR-0018](../../adr/local/SDR-0018-journal-run.md) | A journal line names the screening that wrote it (`run` key) | accepted | 2026-10-16 | Contestability, Operability | yes — `classify --run` receives `{{workflow.name}}` from the `WorkflowTemplate` |
| [SDR-0019](../../adr/local/SDR-0019-documentation-publique.md) | Documentation audience: `public` | accepted — superseded by ADR-0008 | 2026-10-17 | Contestability | not applicable — superseded |
| [SDR-0020](../../adr/local/SDR-0020-readme-en-anglais.md) | The README in English, like those of `regis` and `knock` | accepted — superseded by SDR-0022 | 2026-10-17 | Contestability | not applicable — superseded |
| [SDR-0021](../../adr/local/SDR-0021-screen-et-repartition.md) | A verb that runs both tools, and one Workflow per policy | accepted — superseded by SDR-0024 | 2026-10-17 | Operability, against Thinness | not applicable — superseded |
| [SDR-0022](../../adr/local/SDR-0022-documentation-en-anglais.md) | Documentation in English; ADRs, discovery and commits in French | accepted — superseded by ADR-0002 | 2026-10-17 | Contestability | not applicable — superseded |
| [SDR-0023](../../adr/local/SDR-0023-workflow-github.md) | Off the cluster, a reusable GitHub workflow, and the journal on a branch of the calling repository | accepted | 2026-10-17 | Operability and Contestability, against Thinness | yes — the bench `extra-screen-example.yml` proven on GitHub on 2026-10-17, repair promoted included |
| [SDR-0024](../../adr/local/SDR-0024-repartition-sans-fusion.md) | A verb that runs both tools, and one Workflow per policy that writes its own journal | accepted | 2026-11-14 | Operability, Contestability, against Thinness | yes — change `journal-stockage-objet` |
| [SDR-0025](../../adr/local/SDR-0025-journal-en-segments.md) | In the cluster, the journal as immutable segments under a versioned S3 prefix | accepted | 2026-11-14 | Contestability, against Thinness | yes — change `journal-stockage-objet` |
| [SDR-0026](../../adr/local/SDR-0026-drop-the-shared-ci-socle.md) | No CI socle shared with `regis` and `knock`: `uske` owns its `.github/` | accepted | 2026-12-12 | Operability | yes — `socle-drift` removed |
| [SDR-0027](../../adr/local/SDR-0027-commit-scopes-without-socle.md) | Commit scopes without `socle` | accepted | 2026-12-12 | Contestability | yes |
| [0030](../../adr/local/0030-reports-on-the-journal-branch.md) | Off the cluster, the reports a journal line cites live on the journal branch (amends `SDR-0023`) | accepted | 2026-12-16 | Contestability, against Thinness | yes — tests of the journal hook; the bench re-ran a job that judged (run 39028551786) and kept its report |
| [0031](../../adr/local/0031-renovate-for-mise.md) | Renovate also updates `mise.toml` and the bench's Helm charts (extends 0029) | accepted | 2026-12-17 | Operability | yes — `renovate.json5` enables the `mise` manager; the first Renovate pass will show it |
| [0032](../../adr/local/0032-grype-cache-in-screen.md) | The `screen` job keeps its grype database cache (supersedes ADR-0030 for that one cache) | accepted | 2026-12-18 | Operability | yes — `.github/check-pipeline.sh` excuses only that cache |
| [0033](../../adr/local/0033-journal-lines-are-cloudevents.md) | Journal lines are CloudEvents, the contract with the adapters that carry decisions | accepted | 2026-12-19 | Contestability | yes — `tests/test_events.py`; change `journal-lines-as-cloudevents` |
| [0034](../../adr/local/0034-notify-sends-journal-events.md) | A notify step sends journal events to adapters, GitHub Issues first | accepted | 2026-12-19 | Contestability | yes — `tests/test_notify.py`, `tests/test_github_issues.py`; change `notify-owners` |
| [0035](../../adr/local/0035-merge-on-the-maintainers-order.md) | The agent merges a pull request on the maintainer's order, and only then (supersedes ADR-0022) | accepted | 2027-01-02 | Operability | yes — `.claude/settings.json` asks before `gh pr merge` |

### The ontrack-engineering track

The "Does the repository conform?" column names the issue or pull request that closes the gap; `npx
ontrack check` measures it.

| ID | Convention | Status | Date | Does the repository conform? |
|----|------------|--------|------|------------------------------|
| [ADR-0001](../../adr/ontrack-engineering/ADR-0001-record-architecture-decisions.md) | Record architecture decisions | accepted | 2026-11-14 | yes |
| [ADR-0002](../../adr/ontrack-engineering/ADR-0002-localization.md) | Localization | accepted | 2026-12-12 | **no** — #88 |
| [ADR-0003](../../adr/ontrack-engineering/ADR-0003-architecture.md) | Software architecture | accepted | 2026-09-20 | **no** — `DEBT-01` |
| [ADR-0004](../../adr/ontrack-engineering/ADR-0004-languages.md) | Languages | accepted | 2026-09-20 | yes |
| [ADR-0005](../../adr/ontrack-engineering/ADR-0005-validation.md) | Validation | accepted | 2026-09-20 | yes — `DEBT-02` closed |
| [ADR-0006](../../adr/ontrack-engineering/ADR-0006-commits.md) | Commits | accepted — superseded by SDR-0027 | 2026-12-12 | not applicable — superseded |
| [ADR-0007](../../adr/ontrack-engineering/ADR-0007-tests.md) | Tests | accepted | 2026-09-20 | yes |
| [ADR-0008](../../adr/ontrack-engineering/ADR-0008-documentation.md) | Documentation | accepted | 2026-10-17 | yes |
| [ADR-0009](../../adr/ontrack-engineering/ADR-0009-branching.md) | Branching | accepted | 2026-12-12 | yes |
| [ADR-0010](../../adr/ontrack-engineering/ADR-0010-architecture-documentation.md) | Architecture documentation | accepted | 2026-12-12 | yes |
| [ADR-0011](../../adr/ontrack-engineering/ADR-0011-forge-and-ci.md) | Forge and continuous integration | accepted | 2026-12-12 | **no** — #80, #86 |
| [ADR-0012](../../adr/ontrack-engineering/ADR-0012-delivery.md) | Delivery | accepted | 2026-12-12 | **no** — #81 |
| [ADR-0013](../../adr/ontrack-engineering/ADR-0013-frontend.md) | Frontend | rejected | 2026-12-12 | not applicable — rejected |
| [ADR-0014](../../adr/ontrack-engineering/ADR-0014-work-tracking.md) | Work tracking | accepted | 2026-12-12 | yes |
| [ADR-0015](../../adr/ontrack-engineering/ADR-0015-secrets.md) | Secrets | accepted | 2026-12-12 | yes — #91 |
| [ADR-0016](../../adr/ontrack-engineering/ADR-0016-changes.md) | Changes | accepted | 2026-12-12 | yes — #90 |
| [ADR-0017](../../adr/ontrack-engineering/ADR-0017-agent-tooling.md) | Agent tooling | accepted | 2026-12-12 | yes |
| [ADR-0018](../../adr/ontrack-engineering/ADR-0018-dependencies.md) | Dependencies | accepted | 2026-12-12 | **no** — #84 |
| [ADR-0019](../../adr/ontrack-engineering/ADR-0019-vulnerabilities.md) | Vulnerabilities | accepted | 2026-12-12 | **no** — #85 |
| [ADR-0020](../../adr/ontrack-engineering/ADR-0020-adding-dependencies.md) | Adding a dependency | accepted | 2026-12-12 | yes |
| [ADR-0021](../../adr/ontrack-engineering/ADR-0021-build-provenance.md) | Build provenance | accepted | 2026-12-12 | **no** — #86 |
| [ADR-0022](../../adr/ontrack-engineering/ADR-0022-review-and-merge.md) | Review and merge | accepted — superseded by 0035 | 2026-12-12 | not applicable — superseded |
| [ADR-0023](../../adr/ontrack-engineering/ADR-0023-license.md) | License | accepted | 2026-12-12 | yes |
| [ADR-0024](../../adr/ontrack-engineering/ADR-0024-code-scanning.md) | Code scanning | accepted | 2026-12-12 | **no** — #86 |
| [ADR-0025](../../adr/ontrack-engineering/ADR-0025-tools.md) | Tools outside the package manager | accepted | 2026-12-12 | yes — #91 |
| [ADR-0026](../../adr/ontrack-engineering/ADR-0026-agent-identity.md) | Agent identity | accepted | 2026-12-12 | yes |
| [ADR-0027](../../adr/ontrack-engineering/ADR-0027-infrastructure.md) | Infrastructure | rejected | 2026-12-12 | not applicable — rejected |
| [ADR-0028](../../adr/ontrack-engineering/ADR-0028-writing.md) | Writing | accepted | 2026-12-12 | yes — #92 |

## Open gaps

The gaps between what the decisions say and what the repository does carry a `DEBT-nn` identifier
and live in *Risks and Technical Debts*. The "Does the repository conform?" column of the log
points there instead of restating the state: two places for the same fact contradict each other
sooner or later.

**One arbitration between goals is already written**: `SDR-0005` adds a dependency, against
Thinness, in the name of Safety. The ranking of the goals settles it — that is what it is for.
