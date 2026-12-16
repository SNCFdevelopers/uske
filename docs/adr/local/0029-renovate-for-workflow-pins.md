---
adr: "0029"
slug: renovate-for-workflow-pins
title: Keep Renovate for the versions written in workflows
status: accepted
date: 2026-12-16
authors: [Tristan Rivoallan]
supersedes: []
---

# Keep Renovate for the versions written in workflows

## Status

Accepted

## Context

[ADR-0018](../ontrack-engineering/ADR-0018-dependencies.md) rules
`dependencies.updater: dependabot`, with only patches merged
automatically.

`extra-screen.yml` is a reusable workflow that other repositories call. It
pins the images of `regis`, `knock` and BuildKit in `env:` variables, so a
caller gets the same trio for a given `uske` version. Renovate followed them
through `# renovate:` comments. Dependabot cannot read a version in a
variable, and moving the pins to a file it reads would break the trio
callers rely on.

## Decision

We will use Dependabot for every package manager, as ADR-0018 rules, and
keep Renovate only where Dependabot does not suffice: the versions written
in workflows after a `# renovate: datasource=... depName=...` comment.

- `.github/renovate.json5` enables only the `custom.regex` manager of the
  `customManagers:githubActionsVersions` preset.
- It follows ADR-0018's rules: a 7-day minimum release age, and only
  patches merged without a person.
- `renovate.yml` runs it self-hosted, with the CI app's token.

## Consequences

### Positive

- The screen's images keep their automatic updates.
- Each package manager has a single updater.

### Negative

- Two updaters to keep running, each with its own configuration.

## Alternatives Considered

- **Dependabot only, the pins bumped by hand.** Rejected: nothing would
  signal a new `regis` or `knock` release.
- **A file per image for Dependabot, kept equal to the workflow by a test.**
  Rejected: each update needs a person to copy the version.

## References

- [ADR-0018 Dependencies](../ontrack-engineering/ADR-0018-dependencies.md)
