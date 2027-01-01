## ADDED Requirements

### Requirement: An exception written by hand names a person and a rationale

`uske import` SHALL refuse a `placed-by-exception` line whose `arbitration` lacks `by` (who
decided) or `reason` (why), or carries an empty one. The message SHALL name the file, the line and
each missing key. Nothing is then imported.

#### Scenario: No rationale

- **GIVEN** a `<policy>.journal.jsonl` line in state `placed-by-exception`, whose `arbitration`
  holds only `by`
- **WHEN** `uske import` reads it
- **THEN** the command exits with code 1, names the file, the line and `arbitration.reason`, and
  writes nothing
