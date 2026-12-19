## ADDED Requirements

### Requirement: Each journal line is a CloudEvent

Every line `uske` writes to a journal SHALL be one CloudEvent 1.0 in structured JSON mode, on one
line. It SHALL carry `specversion` `1.0`, `id`, `source`, `type`, `subject` (the image digest),
`time` (when `uske` wrote the line, `%Y-%m-%dT%H:%M:%SZ`), `datacontenttype`
`application/json`, `dataschema` (the URL of `journal-data-v1.schema.json`) and `data`. `data`
SHALL hold every other key of the line, and MUST NOT repeat `ts` or `digest`. Reading a journal
line that is not such an event MUST fail as an unreadable line, naming its file and line number.

#### Scenario: A recorded verdict

- **GIVEN** a policy `p` whose import owners are `group:default/team-a`
- **WHEN** `uske record --instance https://uske.example` writes a `quarantine` line on digest D
- **THEN** the journal holds one event whose `subject` is D, whose `source` is
  `https://uske.example/policies/p`, and whose `data` holds `state: quarantine` and
  `owners: ["group:default/team-a"]`

#### Scenario: A flat line in the journal

- **GIVEN** a journal file holding a line without `specversion`
- **WHEN** `uske record` or `uske decisions` reads it
- **THEN** the command exits with code 1 and names the file and line, and writes nothing

### Requirement: The type is stable and the state lives in data

A line that records a placement (it carries `placed`) SHALL have the type
`io.github.sncfdevelopers.uske.placement.recorded`; every other line SHALL have the type
`io.github.sncfdevelopers.uske.decision.recorded`. The state SHALL appear only in `data.state`.

#### Scenario: A placement line

- **WHEN** a placement line on source digest S records the placed digest P
- **THEN** its type is `…placement.recorded`, its subject is S and `data.placed` is P

### Requirement: The source names the instance and the policy

`source` SHALL be `<instance>/policies/<policy>`. The instance SHALL come from `--instance`, or
else from `USKE_INSTANCE`, and MUST be an absolute URI without query, fragment or final `/`. A
command that writes the journal (`record`, `import`, `screen` unless `--judge-only`) MUST exit
with code 1 before writing anything when the instance is missing or invalid.

#### Scenario: No instance

- **GIVEN** neither `--instance` nor `USKE_INSTANCE`
- **WHEN** `uske record` runs
- **THEN** it exits with code 1, names `USKE_INSTANCE`, and the journal is unchanged

### Requirement: The id is deterministic

`id` SHALL be the lowercase hexadecimal SHA-256 of the event's JSON without `id`, keys sorted,
no whitespace, UTF-8. The same line written twice for the same policy and instance SHALL get the
same `id`; a change to any attribute or to `data` SHALL change it.

#### Scenario: A resent line

- **WHEN** an adapter receives the same journal line twice
- **THEN** both events carry the same `id`

### Requirement: data carries the policy's owners

`data.owners` SHALL list the owners of the policy, each once, in order: for each import, its own
`owners`, or else `spec.defaults.owners`. A policy without owners SHALL give an empty list.

#### Scenario: An import that replaces the default owners

- **GIVEN** defaults owned by `group:default/platform`, import `a` without owners and import `b`
  owned by `group:default/b`
- **THEN** `data.owners` is `["group:default/platform", "group:default/b"]`

### Requirement: Lines written by hand stay flat until imported

A line in `<policy>.journal.jsonl` SHALL stay a flat JSON object. `uske import` SHALL wrap it in
the envelope when it writes it, with `ts_origin` and `run` in `data`.

#### Scenario: An abandonment written by hand

- **GIVEN** a flat `abandoned` line in `p.journal.jsonl`
- **WHEN** `uske import` runs
- **THEN** the journal gains one `…decision.recorded` event whose `data.ts_origin` is the line's
  `ts`

### Requirement: People read the flat view

`uske decisions` SHALL render each event as its flat line: `time` as `ts`, `subject` as `digest`,
then `data` without `owners`.

#### Scenario: The golden rendering is unchanged

- **WHEN** `uske decisions` reads a journal of events
- **THEN** its text and Markdown renderings match those of the same lines before this change
