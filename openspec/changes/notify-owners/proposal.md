---
summary: >-
  A notify step sends each policy's new journal lines, as CloudEvents, to sink URLs; a first adapter keeps one GitHub issue per owner and policy listing what is blocked, by action.
---

# Proposal: notify the owning teams

Issue #136 (send decisions to their owners, GitHub Issues first), under initiative #138 (decisions reach the owning teams).
Quality goal: **Contestability**.

## Why

A quarantine is recorded, and nobody hears about it. The owning team finds out weeks later,
when its deployment is stuck. Each journal line is now a CloudEvent naming its owners (#135, journal lines as CloudEvents),
so uske can hand decisions to adapters without knowing their targets.

## What Changes

- New command `uske notify`: posts the journal lines each sink has not accepted yet, over the
  CloudEvents HTTP binding. A cursor per policy and sink lives under `cursors/` next to the
  journals. A failed sink is reported and exits 0.
- New command `uske adapt github`: one issue per (owner, policy), listing what is blocked in
  sections by action, with the line to merge to reopen or record an exception. What only the
  operators can fix goes to their own issue. It listens for
  `notify`, or replays a journal.
- The child Workflow runs `notify` after each policy, failed or not. Sinks come from the
  optional ConfigMap `uske-notify`.
- New reusable workflow `extra-notify.yml`, opt-in, with `issues: write` only.

Durable choices: [ADR 0034](../../../docs/adr/local/0034-notify-sends-journal-events.md).

## Capabilities

### New Capabilities

- `notify`: delivery to sinks, the cursor, and the GitHub Issues adapter.

### Modified Capabilities

None: the stores gain the cursor, whose requirements live in `notify`.

## Impact

`uske/notify.py`, `uske/github_issues.py`, `uske/receive.py` (new), `uske/journal.py`,
`uske/cli.py`. No new dependency: `urllib` and `http.server`. Deployment: a `notify` step in
`uske-policy`, ConfigMap and Secret `uske-notify`, both optional. Docs: a reference page, the
operate guide, the GitHub guide.
