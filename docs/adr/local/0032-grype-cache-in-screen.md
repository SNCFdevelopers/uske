---
adr: "0032"
slug: grype-cache-in-screen
title: The screen job keeps its grype database cache
status: accepted
date: 2026-12-18
authors: [Tristan Rivoallan]
supersedes: [ontrack-engineering/ADR-0030]
check: sh .github/check-pipeline.sh
instructions:
  - "Never filter on changed paths the pipeline a merge waits for, nor a scan. Skip jobs instead, and read the forge's required checks before narrowing anything."
  - "Before adding a cache, read the job's permissions and secrets. Never cache in a job that publishes, deploys, signs, reads a secret or holds a write permission; the one exception is the grype database of the `screen` job in `extra-screen.yml`."
  - "Give every job a timeout within `pipeline.timeout`. Let a new push cancel the superseded run of a change, never a run on the default branch or a release."
traits:
  pipeline:
    timeout: 30
    cache: untrusted-only
---

# The screen job keeps its grype database cache

## Status

Accepted

## Context

[ADR-0030](../ontrack-engineering/ADR-0030-pipeline-optimization.md) ruled
`pipeline.cache: untrusted-only`: a job that publishes, signs, reads a secret
or holds a write permission never caches. #124 removed every cache of
`release.yml` and the `setup-uv` cache of the `screen` job. One cache is left
(#122): the grype vulnerability database in the `screen` job of
`extra-screen.yml`, which holds `contents: write` (the journal) and signs what
it places.

The `github-screening-workflow` spec requires that database to be shared from
one run to the next, one per UTC day, and saved before the screening, so that a
failed screening does not lose it. Without the cache, every screening of every
policy downloads it again from Anchore.

`extra-screen.yml` is a reusable workflow. Its cache lives in the calling
repository, and GitHub scopes it by branch: a run on the default branch reads
only caches written on the default branch, never one written by a pull request
or another branch.

## Decision

We will keep every rule and trait of ADR-0030 and allow one cache: the grype
database (`grype-db-<UTC day>`) in the `screen` job of `extra-screen.yml`.

- The cache holds data that grype reads, never code that a step runs.
- No other cache goes into a trusted job. `.github/check-pipeline.sh` runs
  ADR-0030's check and excuses only that fault; any other fault still fails.

## Consequences

### Positive

- A day's screenings download the database once, as the spec requires.
- ADR-0030's check keeps guarding timeouts, concurrency and every other cache.

### Negative

- Whoever can write a cache on the calling repository's default branch can
  hand the screening a stale or edited database, which would hide
  vulnerabilities. That writer already runs with the trust of that branch.
- The check depends on the wording of one message of ADR-0030's check. If the
  track rewords it, the check fails until the script follows.

## Alternatives Considered

- **Remove the cache and amend the spec.** Rejected for now: every screening
  downloads the database again, and a failed screening loses it.
- **Move the download to an untrusted job that hands the database over as an
  artifact.** One more job per screening, for a database the calling repository
  already trusts on its default branch.

## References

- [ADR-0030 Pipeline optimization](../ontrack-engineering/ADR-0030-pipeline-optimization.md)
- `openspec/specs/github-screening-workflow/spec.md`, requirement "The grype
  database is shared from one run to the next, even after a failure"
- [GitHub: restrictions for accessing a cache](https://docs.github.com/en/actions/reference/workflows-and-actions/dependency-caching#restrictions-for-accessing-a-cache)
