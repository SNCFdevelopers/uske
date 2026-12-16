---
adr: SDR-0028
slug: mise-as-task-runner
title: mise tasks as the task runner
status: proposed
date: 2026-12-12
authors: [Tristan Rivoallan]
supersedes: []
---

# mise tasks as the task runner

## Status

Proposed

## Context

The CI and the contributors ran the repository's commands through a `Makefile`: `ci-tools`,
`lint`, `test`, `security`, `image`, `smoke` and `settings`. `mise.toml` already pins
`gitleaks` and `zizmor` (ADR-0025), so every contributor needs `mise`, and two tools described
one workflow. `ci-tools` downloaded `argo` with its own pin and checksum, for Linux amd64 only.

## Decision

We will run the repository's commands as tasks in `mise.toml`, under the same names, and delete
the `Makefile`. The CI calls only `mise run <task>`. `argo` moves to `[tools]`, with its checksums
in `mise.lock` for the four platforms the lockfile covers, and `ci-tools` disappears.

## Consequences

### Positive

- One tool installs the pinned binaries and runs the commands, locally and in CI.
- `mise run lint` works on macOS too: `argo` no longer comes from a Linux-only download.
- Recipes are plain shell, without the `$$` escaping and `$(MAKE)` recursion of make.

### Negative

- `smoke` reads its image from `CI_IMAGE` instead of a make variable:
  `CI_IMAGE=<ref> mise run smoke`.
- Each CI job installs mise with `jdx/mise-action` before its first task.
