---
summary: >-
  Each journal line becomes a CloudEvent 1.0 with two stable types, a source that names the instance, a deterministic id and the policy's owners, so adapters can carry decisions without knowing uske's format.
---

# Proposal: journal lines are CloudEvents

Issue #135 (write each journal line as a CloudEvent), under initiative #138 (decisions reach the
owning teams). Quality goal: **Contestability**.

## Why

The teams that own the images need to hear about some decisions where they work: a quarantine in
GitHub Issues or GitLab, a waiver request in ServiceNow. Today a tool that reacts must read the
journal and know uske's line format. uske will not grow a broker (knock ADR 0042 made the same
call). It needs one contract with the adapters that carry decisions (#136, `notify`). The journal
has not been used in production, so its format can change without a migration.

## What Changes

- **BREAKING** Each journal line is a CloudEvent 1.0 in structured JSON mode. A flat line in a
  journal is refused. There is no migration.
- Two stable types: `io.github.sncfdevelopers.uske.decision.recorded` and
  `io.github.sncfdevelopers.uske.placement.recorded`. The state stays in `data.state`.
- `source` is `<instance>/policies/<policy>`. The instance URI comes from `--instance` or
  `USKE_INSTANCE`. A command that writes the journal fails without it.
- `id` is the SHA-256 of the event's canonical JSON, `id` aside.
- `data.owners` copies the policy's owners (Backstage entity refs), as knock stamps them.
- pydantic models check every line read or written. The JSON Schema of `data`,
  `journal-data-v1.schema.json`, is generated from them and published.
- Lines written by hand stay flat in `<policy>.journal.jsonl`; `uske import` wraps them.
- **BREAKING** The legacy state `transformation-required` is no longer read as
  `remediation-required`. A playbook tier under that id is still refused with its new name.
- `uske decisions` keeps its flat view, rebuilt from the envelope, without `owners`.

The durable choices are in [ADR 0033](../../../docs/adr/local/0033-journal-lines-are-cloudevents.md).

## Capabilities

### New Capabilities

- `journal-events`: the envelope of a journal line, its types, source, id, owners and schema.

### Modified Capabilities

None: the stores, the append rule and the decision lookup keep their requirements; they now read
and write the envelope.

## Impact

`uske/events.py` (new), `uske/journal.py`, `uske/results.py`, `uske/decisions.py`, `uske/cli.py`,
`uske/screen.py`, `uske/policies.py`, `uske/outcomes.py`. New dependency: `pydantic` (approved by
Tristan on 2026-12-19). Deployment: the ConfigMap
`uske-journal` gains `USKE_INSTANCE`; `extra-screen.yml` sets it to the calling repository's URL.
Docs: operate guide, glossary, reasons, a reference page on the journal events.
