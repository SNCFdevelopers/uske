# journal-storage Specification

## Purpose
What the journal's storage guarantees, in a directory as under an S3 prefix: the same
lines in the same order; under S3, immutable segments that no write rewrites, in a
versioned bucket; a line written by another `run` since the start of this one wins
before any placement, except over a placement line, which records a fact; and the lines written
by hand, which come in only through the policy repository.

## Requirements

### Requirement: The journal lives in a directory or in segments under an S3 prefix

Every subcommand that takes `--results` SHALL accept a directory or an
`s3://<bucket>/<prefix>` prefix. In a directory, a policy's journal SHALL be the file
`<policy>.jsonl`. Under an S3 prefix, it SHALL be the set of segments
`<policy>/<key>.jsonl`, read in the order of their key and joined end to end; the key SHALL start
with the UTC timestamp of the write, to the microsecond, then carry the `run` and a random part. The
reports SHALL live at `reports/<policy>/<digest>/<name>.<ext>` on both storages, and a
line SHALL cite its report by a path relative to `--results`. The S3 credentials and endpoint
SHALL be read from the S3 client's standard environment variables
(`AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_ENDPOINT_URL`). Both storages MUST return
the same lines in the same order for the same writes.

#### Scenario: The same screening on both storages

- **GIVEN** the same policy, the same verdicts and the same `--epoch`
- **WHEN** `uske screen` runs once with `--results <directory>`, once with
  `--results s3://uske/results`
- **THEN** the journal lines read on both storages are the same, in the same order, and
  each cited `report` exists under the storage where it is cited

### Requirement: A report is named after its judgment

`<name>` SHALL be the sha256, in hexadecimal, of the JSON report the judge wrote, in the cluster
as outside it. The JSON and its readable forms SHALL carry the same name. A file that already
exists under `reports/` MUST NOT be rewritten, except a JSON whose sha256 is not its name: keeping
the same judgment again SHALL replace it. The reports SHALL be written before the line that
cites them.

The report handed to the placer SHALL be the JSON of the report that the last judgment of the
digest cites. A placement line and a closing line (`rebuilt`) are not judgments of the digest. If
that judgment cites no report, or its JSON is missing, the operation MUST be withheld: the report of
an earlier judgment is never handed over.

#### Scenario: A policy relaunched under the same run

- **GIVEN** an `inconclusive` line of `run` R on `sha256:abc…`, and the report it cites
- **WHEN** the policy is relaunched under `run` R, and `sha256:abc…` is judged again with another
  report
- **THEN** the files the first line cites keep their content, and the new line cites another name
- **AND** the report handed to the placer is the one of the new judging
- **AND** replaying the step on the same inputs writes no other file

#### Scenario: A decision without a report

- **GIVEN** an `inconclusive` line that cites a report, then a `direct-placement` line on the same
  digest that cites none
- **WHEN** the plan is approved
- **THEN** the operation is withheld, reason `uske/report-missing`

### Requirement: A report is checked against its name when it is read back

The sha256 of a JSON report SHALL be compared with its name each time it is read from the storage. A
report that does not match MUST NOT be handed to the placer, neither as the evidence of an admission
nor for a re-judgment, and MUST NOT be replayed. Its operation SHALL be withheld, reason
`uske/report-altered`, and the image recorded `inconclusive`, so that it is judged again. When the
altered report is a held image's, its source SHALL be recorded too, with `rebuilt`.

#### Scenario: A kept report was altered

- **GIVEN** a `direct-placement` line, and a cited JSON whose content was changed since
- **WHEN** the plan is approved
- **THEN** the operation is withheld, and the source recorded `inconclusive`, reason
  `uske/report-altered`
- **AND** the next screening judges it again, and its report can be read, even when it is the same

#### Scenario: A held image's report was altered

- **GIVEN** a held image judged `direct-placement`, and its JSON changed since
- **WHEN** the held images are approved
- **THEN** it is not promoted, and the image and its source are recorded `inconclusive`, reason
  `uske/report-altered`

### Requirement: A write adds a segment and rewrites none

A write to a policy's journal SHALL read the whole journal, compute the lines to
add by the usual append rule (append only; a line that repeats a digest's last state under the same
playbook, or a state decided by hand, or that precedes its last line, is not written; the refusal of another transform version is), then, under S3, write these lines as
a **new** segment with `If-None-Match: *`, and in a directory, append them to the file under
a file lock. A write that keeps no line MUST NOT create a segment. `uske` MUST
NOT rewrite or delete an existing segment. A refused `PUT` (segment already present, or storage
unreachable) MUST make the command exit with code 1, and MUST NOT let what these
lines approved be placed.

#### Scenario: Two writes, two segments

- **GIVEN** a journal under S3 that holds one segment
- **WHEN** a `record` step then an `approve` step of the same child each write a line
- **THEN** the policy's prefix holds three segments, the first unchanged, and the journal read
  returns the three lines in the order of the writes

#### Scenario: The storage refuses the write

- **GIVEN** an unreachable storage
- **WHEN** `uske screen` records the sound verdict of a digest
- **THEN** the command exits with code 1, and the placer receives no `--apply-plan`

#### Scenario: Replaying a step

- **GIVEN** a `record` step that has already written its lines
- **WHEN** it is replayed by `argo retry` on the same inputs
- **THEN** no line is kept, and no segment is created

### Requirement: A line written by another run since its start wins

A command that writes for a `run` SHALL know that `run`'s start time: `--since`, which
the parent of a screening sets once and passes to each child, or, for `uske screen`, the time
at which the command starts. Without `--since`, a step subcommand that writes for a `run` MUST
fail rather than guess it. A journal line whose `ts` is later than that start, without
a `run` or from another `run`, SHALL win: the write MUST NOT add this `run`'s lines on
that digest; it SHALL name each of them on its error output with the policy,
the digest, the state, the reason and the date of the line that wins; it SHALL write the other
lines, then MUST exit with code 1. The lines of one `run`, those `uske import` writes
for it included, are never a conflict with each other. A placement line (which carries
`placed`) records a fact, the placer having already placed the image: it MUST be written even when
another line wins on its digest, so that the journal stays true to the registry.

#### Scenario: A rejection written during the judging

- **GIVEN** a child of `run` R started at 05:00, then a `rejected` line on digest D
  written without a `run` at 05:10
- **WHEN** the child records at 05:20 a sound verdict on D and one on digest E
- **THEN** the line on E is written, the one on D is not, the error output names D and the
  rejected, and the command exits with code 1 before any placement

#### Scenario: Two steps of the same run

- **GIVEN** a `record` step of `run` R that wrote on D
- **WHEN** a later step of the same `run` writes a placement line on D
- **THEN** the line is written

#### Scenario: A placement recorded after a line that wins

- **GIVEN** a child of `run` R started at 05:00, a `rejected` line on D written without a `run`
  at 05:10, and the placer having already placed D
- **WHEN** the `record-applied` step writes D's placement line at 05:20
- **THEN** the placement line is written, and no line is refused for it

#### Scenario: A step without a start

- **GIVEN** a `record` step run with `--run R` and without `--since`
- **WHEN** it has to write a line
- **THEN** it exits with code 1 without writing anything

### Requirement: On S3, the bucket is versioned

Before its first write under an S3 prefix, a command SHALL check that the bucket's
versioning is enabled, and MUST fail with `error:` and code 1, writing nothing, if it is not
or if the check is refused. `uske` rewrites no segment: an extra version appears
only if something other than `uske` overwrote or deleted a segment, and it makes that visible.

#### Scenario: A bucket without versioning

- **GIVEN** a bucket whose versioning is suspended
- **WHEN** `uske screen --results s3://<that bucket>/results` has to record a verdict
- **THEN** the command writes `error:` naming the bucket and versioning, exits with
  code 1, and writes neither a report nor a line

### Requirement: Lines written by hand come in through the policy repository

`uske import --policies <repository> --results <storage>` SHALL read, for each policy, the lines
of the `<policy>.journal.jsonl` file placed next to it in the repository, and pour them into the journal
of that policy, as a single segment. Each imported line SHALL receive as its `ts`
the time of the import, the `run` passed to `uske import`, and keep its original timestamp in `ts_origin`. A line whose digest,
state, reason and `ts_origin` are already in the journal MUST NOT be imported again.
A line whose state has been renamed since, such as `quarantine`, SHALL be refused with the new name,
and nothing is imported.
`uske import` MUST NOT read or write anything but these files and the journal; it does not know
git, and reads the repository as it is checked out.

#### Scenario: A closure approved during a screening

- **GIVEN** an abandonment line on D, with a `ts` of 09:00, merged into the repository at 09:30, and a
  `rejected` line on D written by a screening at 09:10
- **WHEN** the next screening imports at 10:00
- **THEN** the abandonment line is in the journal with `ts` 10:00 and `ts_origin` 09:00, and it is
  D's last state

#### Scenario: A line that uses a renamed state

- **GIVEN** a `<policy>.journal.jsonl` line whose state is `quarantine`
- **WHEN** `uske import` reads it
- **THEN** the command exits with code 1, names the file, the line and `rejected`, and writes nothing

#### Scenario: Importing twice

- **GIVEN** an import already done at the same commit
- **WHEN** `uske import` is run again
- **THEN** no line is added
