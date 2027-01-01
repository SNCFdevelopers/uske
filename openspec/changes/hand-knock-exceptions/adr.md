# ADR review: hand-knock-exceptions

In-force ADRs reviewed: every accepted ADR under `docs/adr/local/` and
`docs/adr/ontrack-engineering/`, in particular SDR-0016 (the journal), ADR 0033 (journal lines are
CloudEvents) and ADR-0005 (pydantic at the boundary). None is superseded: `arbitration` stays an
open object in the published schema, and only the hand-written line is checked.

New durable decision, to record with the second part: a merged `placed-by-exception` line is the
approval knock acts on.
