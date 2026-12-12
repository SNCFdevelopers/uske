---
adr: SDR-0027
slug: commit-scopes-without-socle
title: Commit scopes without socle
status: accepted
date: 2026-12-12
authors: [Tristan Rivoallan]
supersedes: [ontrack-engineering/ADR-0006]
check: npx --no-install ontrack-engineering-check ADR-0006
traits:
  commits:
    scopes: [journal, outcomes, gate, ci, deps]
    tool: commitlint
---

# Commit scopes without socle

## Status

Accepted

## Context

[ADR-0006](../ontrack-engineering/ADR-0006-commits.md) ruled the commit format for this
repository, with the scopes `journal`, `outcomes`, `gate`, `socle`, `ci` and `deps`. The `socle`
scope named the CI files shared byte-identical with `regis` and `knock`.
[SDR-0026](SDR-0026-drop-the-shared-ci-socle.md) dropped that shared socle: those files are now
ordinary files of this repository, and a change to them is a `ci` change.

## Decision

We will drop the `socle` scope. The scopes are `journal`, `outcomes`, `gate`, `ci` and `deps`.
`tool: commitlint` and the check carry over from ADR-0006 unchanged.

## Consequences

### Positive

- The scope list names only areas that exist in this repository.

### Negative

- Older commits keep the `socle` scope; filtering the history on `ci` misses them.

### Neutral

- Every other part of ADR-0006 stays as ruled.

## Alternatives Considered

- **Keep `socle` as an unused scope.** Rejected: a scope that names nothing invites guesses.

## References

- [ADR-0006 Commits](../ontrack-engineering/ADR-0006-commits.md), which this ADR supersedes
- [SDR-0026 Drop the shared CI socle](SDR-0026-drop-the-shared-ci-socle.md)
