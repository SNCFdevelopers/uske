---
adr: ADR-0006
slug: commits
title: Commits
status: accepted
revision: 2
date: 2026-12-12
authors: [Tristan Rivoallan]
supersedes: [local/SDR-0017]
check: npx --no-install ontrack-engineering-check ADR-0006
traits:
  commits:
    scopes: [journal, outcomes, gate, socle, ci, deps]
    tool: none
---

# Commits

## Status

Accepted

## Context

While these keys are empty, an agent writing a commit message **invents a
scope**: `fix(api)`, then `fix(backend)`, then `fix(server)` for the same
place. The history can no longer be filtered, and a release generated from
the messages sorts changes into the wrong places. Once the list is written,
the agent picks from it.

**The format itself is not decided here.** ontrack-engineering requires
[Conventional Commits](https://www.conventionalcommits.org/) and its eleven
types. What is yours to decide is the **scope vocabulary** of this
repository, and the **tool** that enforces it, or the absence of one.

**What `rejected` means in this ADR**, then: that you name neither scopes
nor a tool. Not that you refuse the format, which does not depend on you. A
single-area repository with no pipeline is the typical case.

## Decision

**What ontrack-engineering fixes, and is not up for ruling:** the Conventional
Commits format, its **eleven types** (`feat`, `fix`, `docs`, `style`,
`refactor`, `perf`, `test`, `build`, `ci`, `chore`, `revert`) and its
breaking-change syntax. It is the one thing that makes histories comparable
from one repository to the next.

**What ontrack-engineering recommends for the tool, and why.**

| Key | Recommended value | Reason |
| --- | --- | --- |
| `commits.tool` | `commitlint` | **if this repository generates its versions from commit messages**: an off-format message then produces a wrong version, and review does not catch it reliably |

**Check that premise first.** If you set versions by hand, the
recommendation falls, and `none` is just as good a value. The reason rests
on that premise and only holds for repositories it describes.

**For `commits.scopes`, ontrack-engineering has no value to recommend**, and that is
information: scopes name **your** areas, and ontrack-engineering does not know them.
A default list would be a guess dressed as a recommendation. Write one word
per area you want to be able to filter on, and not one more. **`[]` is a
full value**: a single-area repository has nothing to name, and a list
invented on adoption ages worse than no list.

**Ruling, and where it departs from the recommendation.** Ruled by Tristan Rivoallan on 2026-12-12.
This ADR supersedes [SDR-0017](../local/SDR-0017-socle-commun.md) for
commits, which ruled free scopes and `commitlint`. `tool: none` instead of
`commitlint`, as `regis` rules it: no commitlint and no hook. The format is
held by the shared `pr-title.yml` workflow (required check `pr-title`) on
the pull request title, which becomes the squashed commit's message
(`squash_merge_commit_title: PR_TITLE`); intermediate commits are not
checked, since they disappear at squash. `scopes` is observed: the scopes the
history of `main` already uses, except `main`, which Release Please writes
itself.

## Consequences

### Positive

- An agent picks a scope from a closed list instead of inventing one, so
  the history can be filtered by area.
- With `commitlint` in CI, an off-format message is refused before it can
  produce a wrong version.

### Negative

- `commitlint` is one more dependency and one more CI job to keep working.
- A closed scope list has to be updated when the repository grows a new
  area; until then, the new area has no scope.

### Neutral

- The eleven types and the breaking-change syntax apply whatever you rule
  here.

## Alternatives Considered

### A closed list of scopes

One word per area of the repository, decided once. Filterable history; the
list needs updating when areas change.

### No scopes

`feat:` with no parentheses. A sound value for a single-area repository;
write `[]`, not nothing.

### `commitlint`

The reference tool, run in CI: it refuses the pull request, so it also
protects what arrives through the forge.

### `hook`

A local check before each commit. It warns earlier, but it does not see what
is pushed from a machine that does not have it installed.

### No tool

Review keeps the convention. Enough when versions are set by hand.

## References

- Suggested skills: `commit` from `source-control@melodic-software`.
- [Conventional Commits](https://www.conventionalcommits.org/).
- [ADR-0001](ADR-0001-record-architecture-decisions.md): how ontrack-engineering ADRs are ruled on.
- [ADR-0009](ADR-0009-branching.md): with `squash`, the merge message is the one that carries the type.

**The keys.**

| Key | What it holds | Allowed values |
| --- | --- | --- |
| `commits.scopes` | the scopes allowed in this repository | a list of words, or `[]` |
| `commits.tool` | what enforces the convention, and **where** | `commitlint` in CI, `hook` locally, or `none` |

**What these keys do not cover:** the eleven types and the breaking-change
syntax. They come from ontrack-engineering and are not declared here.

**An empty key is not a value**: both are required. `[]` and `none` are
values; empty is not. The value is written in this file and nowhere else;
whoever needs it links here. See ADR-0001 for the check command.

**Revisions.** What changed in the convention at each revision, and what
a repository that already ruled must rule on again.

- Revision 2: in a new repository with no `origin` remote, the check reads every commit instead of failing on a missing `origin/HEAD`. The keys are unchanged: nothing to rule on again.
