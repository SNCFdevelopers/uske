---
adr: "0034"
slug: notify-sends-journal-events
title: A notify step sends journal events to adapters, GitHub Issues first
status: accepted
date: 2026-12-19
authors: [Tristan Rivoallan]
supersedes: []
instructions:
  - "Never let a failed delivery fail a screening: `notify` reports it and exits 0; only an unreadable journal or configuration exits 1."
  - "Never teach uske a target: a new target is an adapter that receives the journal events, under `uske adapt <target>` or elsewhere."
  - "Never grant `issues: write` in `extra-screen.yml`: the issues come from the opt-in `extra-notify.yml`."
traits:
  notify:
    transport: cloudevents-http-structured
    failure: never-fails-the-screening
    first_adapter: github-issues
---

# A notify step sends journal events to adapters, GitHub Issues first

## Status

Accepted

## Context

A quarantine is recorded in the journal, and the team that owns the image does not hear about
it (#136, under #138). Each journal line is already a CloudEvent naming its owners (ADR 0033).
Nothing is deployed, and no broker is wanted (knock ADR 0042).

## Decision

We will add a `notify` step and adapters behind it.

- `notify` posts each policy's new journal lines, unchanged, to a list of sink URLs. It uses the
  CloudEvents HTTP binding in structured mode.
- A cursor per policy and sink, next to the journal, holds the id of the last accepted event.
  A failed sink keeps its lines for the next screening.
- A failed delivery never fails the screening.
- The first adapter, `uske adapt github`, keeps one issue per owner and policy. It lists what
  is blocked for them, by the action it needs, and closes when none is left. Its state lives
  in the issue itself.
- The reason routes an image: the owners write the policies, so a policy fix is theirs. A
  judge that keeps failing goes to the operators' issue, never to the owners.
- Off the cluster, a second reusable workflow, `extra-notify.yml`, replays the journal into the
  adapter. A caller opts in by calling it and granting `issues: write`.

## Consequences

### Positive

- A team hears about a quarantine where it works, without uske knowing GitHub.
- GitLab and ServiceNow come as adapters on the same contract.
- The adapter keeps nothing between calls: a resent or replayed event changes nothing.

### Negative

- A sink down for long receives a backlog at once.
- An issue's hidden state grows with every image the policy ever had.

### Neutral

- The cursor is the one object uske overwrites in the bucket; versioning keeps its history.

## Alternatives Considered

- **A broker**: one producer and no latency need (knock ADR 0042).
- **One issue per digest**: re-judging a fleet would open thousands of issues.
- **Issues by default in `extra-screen.yml`**: every caller would have to grant
  `issues: write`. Tristan chose opt-in on 2026-12-19.
- **The adapter in its own repository**: one more release to keep in step while the contract
  still moves. It can move out later.

## References

- Issue #136, `notify`; #138, decisions reach the owning teams; ADR 0033.
- [CloudEvents HTTP binding](https://github.com/cloudevents/spec/blob/v1.0.2/cloudevents/bindings/http-protocol-binding.md)
- Change `notify-owners`; `docs/reference/notify.md`.
