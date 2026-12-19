---
adr: "0033"
slug: journal-lines-are-cloudevents
title: Journal lines are CloudEvents
status: accepted
date: 2026-12-19
authors: [Tristan Rivoallan]
supersedes: []
instructions:
  - "Write a journal line only through `uske.events.Envelope`; never append a flat line to a journal, and never write `ts` or `digest` inside `data`."
  - "Never rename a journal event type, nor edit a released `journal-data-v<N>.schema.json`: a breaking change to `data` gets a new schema file and a new `dataschema`."
traits:
  journal:
    format: cloudevents
    type_prefix: io.github.sncfdevelopers.uske
---

# Journal lines are CloudEvents

## Status

Accepted

## Context

The journal records every decision, one line per decision, appended and never rewritten
(SDR-0016, SDR-0025). The teams that own the images need to hear about some of them in their own
tools: GitHub Issues first, then GitLab and ServiceNow (#136). Today a tool that reacts must read
the journal and know uske's line format.

knock refused a broker for its scan pipeline (knock ADR 0042), and uske follows: an adapter per
target, behind one contract. The journal has not run in production, so its format can change
without a migration.

## Decision

We will write each journal line as a CloudEvent 1.0 in structured JSON mode, and that line is
what an adapter receives.

- Two stable types under `io.github.sncfdevelopers.uske`: `decision.recorded` and
  `placement.recorded`. The state lives in `data.state`.
- `source` is `<instance>/policies/<policy>`; the instance URI is configuration
  (`USKE_INSTANCE`), required to write.
- `subject` is the image digest, `time` the moment uske wrote the line.
- `id` is the SHA-256 of the event's canonical JSON, `id` aside.
- `data` holds the rest of the line and the policy's `owners`; a versioned JSON Schema
  describes it.

Lines written by hand stay flat in `<policy>.journal.jsonl`; `uske import` wraps them. Inside
uske, lines stay flat: the envelope is applied at the store boundary.

## Consequences

### Positive

- An adapter filters on `type`, routes on `data.owners` and deduplicates on `id`, without
  reading a policy or knowing uske's code.
- A state renamed later changes no consumer's filter.
- Two installations never mix their events: `source` names the instance.

### Negative

- Each line is about three times longer.
- Every installation must name itself before it can write.
- A hand-written line can no longer be appended to a journal directly; it goes through
  `uske import`.

### Neutral

- The legacy state `transformation-required` is dropped with the old format.
- The line vocabulary of SDR-0016 and SDR-0018 is unchanged, inside `data`.

## Alternatives Considered

- **A broker or bus** next to uske: refused, one producer and no latency need (knock ADR 0042).
- **Flat lines, wrapped only when sent**: two formats to keep in step, and the stored line is
  not what the consumer saw.
- **One type per state** (`decision.quarantine`): breaks consumer filters on every rename.
- **CDEvents**: no event fits an admission decision; custom CDEvents are discouraged by the
  spec itself.
- **A random id (ULID)**: a resent event would look new to a consumer.

## References

- Issue #135, write each journal line as a CloudEvent; #136, `notify`.
- [CloudEvents 1.0](https://github.com/cloudevents/spec/blob/v1.0.2/cloudevents/spec.md)
- Change `journal-lines-as-cloudevents`; `docs/reference/journal-events.md`.
