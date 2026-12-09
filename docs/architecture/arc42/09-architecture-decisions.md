# Architecture Decisions

## Overview

The architecture decisions of this repository live in [`docs/adr/`](../../adr/), one per file, in
MADR format. This section is their **log**: it points to them, and copies neither their context,
nor their options, nor their values — each ADR says that its values are written in it "and nowhere
else", and that is what keeps them from being contradicted here.

Twenty-two ADRs to date, all decided, of which six are superseded — two by `SDR-0017`,
one each by `SDR-0019`, `SDR-0020`, `SDR-0022` and `SDR-0024`; sixteen are therefore in force. Eleven are inherited from the method — see *Architecture
Constraints*: ten questions that it asks every repository adopting it, and the rule that says how
to answer them. Eleven are specific to `uske`: `SDR-0016` to `SDR-0026`. A new decision is written
when a choice is expensive to undo, touches several blocks, arbitrates between two quality goals,
or constrains the following changes.

**The numbering is the method's, gaps included.** It jumps from `SDR-0011` to `SDR-0016`.
**`SDR-0012` does not exist upstream either** — checked on 2026-09-20 in the package resources,
where this number is used only as the name of an orphan ADR in a test of the tool. **`SDR-0013` was
withdrawn on 2026-10-16, before the repository was opened**: it summarised internal requirements of
the employer, and the question it asked (the frontend) does not arise here, since `uske` serves no
interface. `SDR-0014` and `SDR-0015` were never written in this repository. A gap in the sequence
therefore signals **no lost decision**, and this repository does not renumber: it would then carry
numbers that the method no longer recognises.

**This log also lists the questions that are still open.** A `proposed` ADR is a question asked and
not settled: it constrains nothing, and the repository neither conforms to it nor departs from it.
It still appears in the log — knowing what remains to be decided is worth as much as knowing what
has been.

**An `accepted` ADR is not corrected**: its body is frozen
([`SDR-0001`](../../adr/SDR-0001-record-architecture-decisions.md)). To go back on a decision, a new
ADR names it in its `supersedes:`; the old one stays in the directory, which is a log and not the
list of what is in force. To date, five supersede others: `SDR-0017` supersedes `SDR-0006` and
`SDR-0010`, `SDR-0019` supersedes `SDR-0008`, `SDR-0020` supersedes `SDR-0002`, `SDR-0022`
supersedes `SDR-0020`, and `SDR-0024` supersedes `SDR-0021`.

## Decision Log

| ID | Decision | Status | Date | Quality goal served | Does the repository conform? |
|----|----------|--------|------|---------------------|------------------------------|
| [SDR-0001](../../adr/SDR-0001-record-architecture-decisions.md) | How decisions are recorded | accepted | 2026-08-29 | Contestability | yes |
| [SDR-0002](../../adr/SDR-0002-localization.md) | Language of each medium | accepted — superseded by SDR-0020 | 2026-09-20 | Operability | not applicable — superseded |
| [SDR-0003](../../adr/SDR-0003-architecture.md) | Architecture pattern, and where this document lives | accepted | 2026-09-20 | Safety, Operability | **no** — `DEBT-01` |
| [SDR-0004](../../adr/SDR-0004-languages.md) | Main programming language | accepted | 2026-09-20 | Operability | yes |
| [SDR-0005](../../adr/SDR-0005-validation.md) | Validation at the boundaries and of data files | accepted | 2026-09-20 | Safety, against Thinness | **no** — `DEBT-02` |
| [SDR-0006](../../adr/SDR-0006-commits.md) | Commit scopes, and what enforces the format | accepted — superseded by SDR-0017 | 2026-09-20 | Contestability | not applicable — superseded |
| [SDR-0007](../../adr/SDR-0007-tests.md) | Coverage threshold | accepted | 2026-09-20 | Safety | yes — 91 % measured on 2026-10-16 |
| [SDR-0008](../../adr/SDR-0008-documentation.md) | Documentation tool, root and audience | accepted — superseded by SDR-0019 | 2026-09-20 | Thinness | not applicable — superseded |
| [SDR-0009](../../adr/SDR-0009-branching.md) | Branching and merge model | accepted | 2026-09-20 | Contestability, Operability | yes |
| [SDR-0010](../../adr/SDR-0010-forge-and-ci.md) | Forge, CI pipeline, and what a red build blocks | accepted — superseded by SDR-0017 | 2026-09-20 | Operability | not applicable — superseded |
| [SDR-0011](../../adr/SDR-0011-delivery.md) | Environments served, and what produces a release | accepted | 2026-09-20 | Contestability | yes — release-please connected on 2026-10-16 |
| [SDR-0016](../../adr/SDR-0016-journal-et-transit.md) | Journal vocabulary for a rebuild, and mandatory transit | accepted | 2026-10-10 | Safety, Contestability | yes — first decision specific to `uske` |
| [SDR-0017](../../adr/SDR-0017-socle-commun.md) | Common foundation: title format enforced by CI, blocking CI | accepted | 2026-10-16 | Contestability, Operability | yes |
| [SDR-0018](../../adr/SDR-0018-journal-run.md) | A journal line names the screening that wrote it (`run` key) | accepted | 2026-10-16 | Contestability, Operability | yes — `classify --run` receives `{{workflow.name}}` from the `WorkflowTemplate` |
| [SDR-0019](../../adr/SDR-0019-documentation-publique.md) | Documentation audience: `public` | accepted | 2026-10-17 | Contestability | yes — pages reviewed on 2026-10-17 |
| [SDR-0020](../../adr/SDR-0020-readme-en-anglais.md) | The README in English, like those of `regis` and `knock` | accepted — superseded by SDR-0022 | 2026-10-17 | Contestability | not applicable — superseded |
| [SDR-0021](../../adr/SDR-0021-screen-et-repartition.md) | A verb that runs both tools, and one Workflow per policy | accepted — superseded by SDR-0024 | 2026-10-17 | Operability, against Thinness | not applicable — superseded |
| [SDR-0022](../../adr/SDR-0022-documentation-en-anglais.md) | Documentation in English; ADRs, discovery and commits in French | accepted | 2026-10-17 | Contestability | yes |
| [SDR-0023](../../adr/SDR-0023-workflow-github.md) | Off the cluster, a reusable GitHub workflow, and the journal on a branch of the calling repository | accepted | 2026-10-17 | Operability and Contestability, against Thinness | yes — the bench `extra-screen-example.yml` proven on GitHub on 2026-10-17, repair promoted included |
| [SDR-0024](../../adr/SDR-0024-repartition-sans-fusion.md) | A verb that runs both tools, and one Workflow per policy that writes its own journal | accepted | 2026-11-14 | Operability, Contestability, against Thinness | yes — change `journal-stockage-objet` |
| [SDR-0025](../../adr/SDR-0025-journal-en-segments.md) | In the cluster, the journal as immutable segments under a versioned S3 prefix | accepted | 2026-11-14 | Contestability, against Thinness | yes — change `journal-stockage-objet` |
| [SDR-0026](../../adr/SDR-0026-modele-likec4.md) | Structure diagrams as views of a LikeC4 model; the rest in Mermaid | accepted | 2026-12-09 | — | yes — change `architecture-arc42-likec4` |

## Open gaps

The gaps between what the decisions say and what the repository does carry a `DEBT-nn` identifier
and live in *Risks and Technical Debts*. The "Does the repository conform?" column of the log
points there instead of restating the state: two places for the same fact contradict each other
sooner or later.

**One arbitration between goals is already written**: `SDR-0005` adds a dependency, against
Thinness, in the name of Safety. The ranking of the goals settles it — that is what it is for.
