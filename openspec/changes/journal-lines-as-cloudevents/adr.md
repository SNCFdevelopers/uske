# ADR review: journal-lines-as-cloudevents

ADR review completed for this change.

In-force ADRs reviewed: every accepted ADR under `docs/adr/local/` and
`docs/adr/ontrack-engineering/`, in particular SDR-0016 (journal vocabulary), SDR-0018 (`run`
key), SDR-0025 (journal in S3 segments), ADR-0003 (hexagonal) and ADR-0005 (JSON Schema for data
files). None is superseded: the vocabulary and the storage stay; only the line's envelope changes.

New durable decision:

- [ADR 0033: Journal lines are CloudEvents](../../../docs/adr/local/0033-journal-lines-are-cloudevents.md)
