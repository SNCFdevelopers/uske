## 1. Envelope

- [x] 1.1 `uske/events.py`: types, `Envelope.wrap`, `unwrap`, `event_id`, `check_instance`.
- [x] 1.2 `policies.owners`: each import's owners or the defaults; tests.
- [x] 1.3 Stores (`journal.py`, `results.py`) unwrap on read and wrap on append; `envelope` is a
      required keyword, `None` only for a migration.
- [x] 1.4 `uske decisions` reads events and renders the flat view; golden files unchanged.
- [x] 1.5 pydantic models for the envelope and `data`; the schema is generated from them.
- [x] 1.6 Drop the legacy `transformation-required` journal state; keep the playbook refusal.

## 2. Commands

- [x] 2.1 `--instance` / `USKE_INSTANCE` on `record`, `import` and `screen` (not `--judge-only`).
- [x] 2.2 `import` wraps hand-written lines; `import --from-results` copies events verbatim.
- [x] 2.3 Tests: `tests/test_events.py`; existing tests write journals as events.

## 3. Deployment and docs

- [x] 3.1 ConfigMap `uske-journal` key `USKE_INSTANCE` in the WorkflowTemplate and the bench.
- [x] 3.2 `extra-screen.yml` sets `USKE_INSTANCE` to the calling repository's URL.
- [x] 3.3 JSON Schema `docs/reference/schemas/journal-data-v1.schema.json`, reference page,
      operate guide, glossary, reasons, arc42 section 9.
- [x] 3.4 ADR 0033.

## 4. Proof

- [ ] 4.1 Pull request green, then archive this change.
