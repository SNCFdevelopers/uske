## Context

The journal is one append-only series of JSON lines per policy, in a directory or in S3 segments
(SDR-0025). uske's code reads and writes flat lines everywhere: the append rule, the gate, the
decision lookup. The vocabulary inside a line (SDR-0016, SDR-0018) is settled. Nothing is
deployed yet. Issue #136 will send the same lines to adapters (GitHub Issues first).

## Goals / Non-Goals

**Goals:** a journal line is, byte for byte, the event an adapter receives; an adapter can
filter, route and deduplicate without reading a policy.

**Non-Goals:** sending events (#136); a broker; CDEvents; changing the line vocabulary.

## Decisions

- **The envelope is the storage format, not the domain model.** `uske/events.py` works at the
  store boundary (hexagonal, ADR-0003). It wraps a flat line on write and unwraps it on read. The append
  rule, the gate and the lookup keep working on flat lines. Alternative: carry envelopes through
  the code; rejected, it touches every reader for no behaviour.
- **Two stable types, state in `data`.** A type per state would break every consumer filter when
  a state is renamed, as `transformation-required` was.
- **`id` hashes the whole event, `id` aside.** It covers source, subject, time and data. Two
  lines never share an id by accident, and a resent line keeps it. A hash of a chosen subset
  (run, state, reason) would collide when a line is written without `run`. A retried write never
  duplicates a line: the append rule drops it first.
- **`time` is when uske wrote the line.** A hand-written line keeps its author's date in
  `data.ts_origin`, as today.
- **The instance URI is configuration, required to write.** `--instance` or `USKE_INSTANCE`; no
  default, because a default (the journal's path) would not be unique between installations.
  The cluster reads it from the ConfigMap `uske-journal`; the GitHub workflow uses the calling
  repository's URL.
- **Owners are the policy's, not the import's.** A line names a digest, not an import; the union
  over imports, with knock's inheritance rule, is exact for single-import policies.
- **pydantic models check the envelope and `data`** (ADR-0005, `validation.boundary: pydantic`),
  on read and before each write. The published schema is generated from the `data` model
  (`uv run python -m uske.events`); a test fails when the file drifts. Alternatives weighed: checks
  by hand (schema and code drift apart), the CloudEvents SDK (it checks neither our types nor
  `data`), `jsonschema` on the published file (a second source of truth to keep in step).
- **The schema is a file in the repository**, versioned by its name. A breaking change to `data`
  gets `journal-data-v2.schema.json`.
- **`uske import --from-results` copies events verbatim.** The `/results/` prefix strip for old
  volume journals goes away with the flat format.

## Risks / Trade-offs

- [A multi-import policy notifies every import's owners] → acceptable for #136; a per-import
  `data.import` can come later if a policy needs it.
- [Hand-written lines on the GitHub journal branch can no longer be appended as is] → the guide
  says to run `uske import` on the branch; folding `import` into `extra-screen.yml` is a
  follow-up.
- [The `dataschema` URL points at `main`] → the file name is versioned and never edited once
  released.

## Migration Plan

None: no journal is in production. The GitHub bench writes to a new branch,
`uske-journal-example-events`; the old `uske-journal-example` keeps its flat lines until someone
deletes it.

## Open Questions

- An extension attribute marking a hand-written line, and the merge request that brought it?
  Left to #136, once an adapter needs it.
- Emit CDEvents `artifact.published` for placements? Left to an adapter.
