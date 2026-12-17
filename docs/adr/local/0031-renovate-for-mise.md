---
adr: "0031"
slug: renovate-for-mise
title: Renovate also updates mise.toml and the bench's Helm charts
status: accepted
date: 2026-12-17
authors: [Tristan Rivoallan]
supersedes: []
---

# Renovate also updates mise.toml and the bench's Helm charts

## Status

Accepted

## Context

[Local ADR 0029](0029-renovate-for-workflow-pins.md) keeps Renovate only for
the versions written in workflows. Dependabot does the rest
([ADR-0018](../ontrack-engineering/ADR-0018-dependencies.md)).

Dependabot does not read `mise.toml`. Its tools (argo, gitleaks, zizmor,
vale, syft, grype, and the bench's kubectl, kind, helm and jq) only moved
when a person moved them. Each move also needs `mise lock`, so that
`mise.lock` keeps the checksums. `deploy/kind/up.sh` pins two Helm charts,
Argo Workflows and Dependency-Track, that no updater reads.

## Decision

We will let Renovate update `mise.toml`, with `mise.lock`, and the Helm
charts of `deploy/kind/up.sh`. Dependabot keeps every other package
manager.

- `.github/renovate.json5` enables the `mise` manager next to
  `custom.regex`. Renovate runs `mise lock` in safe mode, with the mise
  version CI pins.
- A chart in `up.sh` sits under a
  `# renovate: datasource=helm registryUrl=... depName=...` comment.
- The `argo` CLI and the Argo Workflows chart are one group: one pull
  request moves both.
- ADR-0018's rules hold: a 7-day minimum release age, and only patches
  merged without a person.

## Consequences

### Positive

- The tools of `mise.toml` and the bench's charts get updates, with their
  checksums.

### Negative

- Renovate covers more ground: a mise or Renovate change can break the
  lock refresh, and its pull requests then come without `mise.lock`.

## Alternatives Considered

- **Bump the pins by hand.** Rejected: that is how syft and grype drifted
  in regis.
- **Dependabot.** Rejected: it has no mise ecosystem.

## References

- [Local ADR 0029](0029-renovate-for-workflow-pins.md)
- [ADR-0018 Dependencies](../ontrack-engineering/ADR-0018-dependencies.md)
- [Renovate's mise manager](https://docs.renovatebot.com/modules/manager/mise/)
