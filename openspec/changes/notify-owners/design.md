## Context

The journal is one append-only series of CloudEvents per policy (ADR 0033). The child Workflow
writes one policy's journal under a mutex. Off the cluster, `extra-screen.yml` writes it to a
branch of the calling repository, and no server runs there.

## Goals / Non-Goals

**Goals:** a quarantine reaches its owners' repository within one screening; a resent event
changes nothing; a failed sink loses nothing.

**Non-Goals:** GitLab and ServiceNow adapters; a broker; reading owners from Backstage.

## Decisions

- **Lines are sent unchanged, one per request**, in structured mode. Batched mode is accepted
  by the receiver but not sent: every sink understands structured.
- **The cursor is the id of the last accepted event**, per policy and sink, stored as
  `cursors/<policy>/<sha256(url)[:16]>.json`. The URL is hashed: it may carry a secret. A
  cursor missing from the journal resends everything, which ids make harmless.
- **The cursor moves to the last success**: a sink failing on the third line gets the third
  line again next time, not the first two.
- **The adapter stores its state in the issue**, in two hidden comments. One holds the issue
  key (source, owner). The other holds, per digest, the time of its last event and what the
  issue lists. An event older than the stored time is ignored. Rejected: a database next to
  the adapter.
- **The reason routes an image, not the state alone.** A reason fixed in the policy file
  goes to its owners, who write it. Another `quarantine` goes to them too. An `inconclusive`
  goes to the operators' issue once it lasts `inconclusive_after` screenings (2). Tristan
  confirmed on 2026-12-19 that owners write their policies and that operators are a team of
  their own. Rejected: a configurable list of states, which mixes the two audiences.
- **Issues are found by label (`uske`) and marker**, not by the search API, whose index lags.
- **The receiver serializes requests**: two events on one issue never race.
- **Off the cluster, the adapter replays the journal** instead of a cursor. The issue's state
  makes the replay idempotent. The job then needs no write access to the journal branch.

## Risks / Trade-offs

- [A large fleet under one owner] → the table shows 200 rows, and the state keeps all. An
  issue body caps at 65,536 characters: thousands of digests need a split, left for later.
- [GitHub's issue list lags a write by seconds] → the adapter remembers the issues it wrote
  while it runs. Two replays a few seconds apart could still open a second issue;
  `extra-notify.yml` runs one at a time per repository. Of two issues on one key, the open one
  wins.
- [`GITHUB_TOKEN` reaches only the calling repository] → `extra-notify.yml` takes an
  `issues-token` secret for a map to other repositories.

## Migration Plan

None: nothing is deployed.

## Open Questions

- The adapter as a Deployment: the guide shows one; `deploy/base` gets it once a cluster
  needs it.
