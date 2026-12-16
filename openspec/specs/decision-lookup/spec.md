# decision-lookup Specification

## Purpose
What `uske decisions` guarantees to whoever reads the journal: it reads it without ever writing it, finds
the decisions on an image and what was rebuilt from it, filters them by state and by day, and
returns them in the file's order, as JSON, text or Markdown with a Mermaid timeline. An
unreadable journal is reported by its file and line; nothing incomplete is ever returned.

## Requirements

### Requirement: Reading the journal never changes it, and says what it read

`uske decisions` MUST NOT write, rewrite or create any file or object under `--results`, which
is a directory or an S3 prefix (`journal-storage`). In a directory, it reads the top-level `*.jsonl`, without
going down into subdirectories; a file's name, without `.jsonl`, is the name of its
policy (its `metadata.name`). Under an S3 prefix, it reads the segments of each
`<policy>/`, outside `reports/`, in the order of their key. `--policy-name` restricts the
reading to the journal of that name: the command runs where the policy repository is not, and so
asks for no policy file. The command SHALL write on the error output each
journal read and its number of lines. A `--results` that is missing or holds no `*.jsonl` MUST make
the command fail with `error:`, code 1 and a reminder that `--results` is the directory or the
S3 prefix where the journals live; an unknown policy name MUST make it fail, listing
the names present. "No decision" and "nothing was read" are never confused.

#### Scenario: A read leaves the journal intact

- **GIVEN** a results directory that holds two journals and a `reports/` subdirectory
- **WHEN** `uske decisions --results <dir>` is run
- **THEN** the content and modification date of both journals are unchanged
- **AND** the decisions of both policies appear in the output
- **AND** the error output names both journals and their number of lines, and nothing under `reports/`

#### Scenario: A read under an S3 prefix

- **GIVEN** an S3 prefix that holds the segments of two policies and reports under `reports/`
- **WHEN** `uske decisions --results s3://uske/results` is run
- **THEN** no segment is created, rewritten or deleted, and the decisions of both policies appear
  in the output

#### Scenario: A single policy, by its name

- **GIVEN** the `redis-7` fixture and a second journal in the same directory
- **WHEN** `uske decisions --policy-name a-4711-redis-7` is run
- **THEN** only the decisions of `a-4711-redis-7` appear in the output

#### Scenario: An unknown policy name

- **GIVEN** the `redis-7` fixture
- **WHEN** `uske decisions --policy-name redis-7` is run
- **THEN** the command exits with code 1 and the error output names `a-4711-redis-7` among the
  names present

#### Scenario: Nothing to read

- **GIVEN** a results directory without any `*.jsonl`
- **WHEN** `uske decisions --results <dir>` is run
- **THEN** the command writes `error:` on the error output and exits with code 1

### Requirement: Finding the decisions on an image and its rebuilds

`IMAGE` SHALL accept a full reference, a `sha256:…` digest or a
`<repository>@sha256:…` form, and resolve it to the set of digests one of whose lines carries that `ref` or
that `digest`. The output MUST contain the lines of these digests, of
their ancestors (the `source` of a kept image, step by step) and of their descendants
(the rebuilds of a source, through `source` and `rebuilt`). A rebuild thus brings its
source, the first gate, but MUST NOT bring its siblings, the other rebuilds of the same
source; a source brings all its rebuilds. No approximate match is attempted: a short reference
matches nothing. When nothing matches, the error output SHALL suggest the full references
of the journal that end with `/<IMAGE>`, or, failing that, recall that the journal holds full
references; the standard output is not changed by it.

#### Scenario: By reference

- **GIVEN** the `redis-7` fixture
- **WHEN** `uske decisions docker.io/library/redis:7.2.8` is run
- **THEN** the output contains the two decisions on `redis:7.2.8`, the quarantine then the exception
- **AND** no decision on `redis:7.2.6` or `redis:7.4.1`

#### Scenario: By digest, with the repository

- **GIVEN** the `redis-7` fixture
- **WHEN** `uske decisions docker.io/library/redis@<digest of redis:7.2.6>` is run
- **THEN** the output contains its two decisions, `quarantine` then `abandoned`

#### Scenario: A source looked up by its reference shows its rebuilds

- **GIVEN** a journal where a kept image, whose reference is taken in the transit, carries `source`
  equal to the digest S of reference R
- **AND** a closure line on S carries `rebuilt` equal to the digest of the kept image
- **WHEN** `uske decisions R` is run
- **THEN** the output contains the lines of S and those of the kept image, with its report

#### Scenario: A rebuild shows its source, not its siblings

- **GIVEN** a journal where source S is in `remediation-required`
- **AND** two kept images H1 and H2 carry `source` equal to S
- **WHEN** `uske decisions` is run with the digest of H1
- **THEN** the output contains the lines of S and of H1, and not those of H2
- **AND** run with the digest of S, it contains the lines of S, H1 and H2

#### Scenario: A short reference

- **GIVEN** the `redis-7` fixture
- **WHEN** `uske decisions redis:7.2.8` is run
- **THEN** the JSON output is `[]` and the command exits with code 0
- **AND** the error output suggests `docker.io/library/redis:7.2.8`

#### Scenario: A reference that nothing extends

- **GIVEN** the `redis-7` fixture
- **WHEN** `uske decisions nginx:1.27` is run
- **THEN** the JSON output is `[]` and the error output recalls that the journal holds full
  references

### Requirement: The order is the journal's

Lines SHALL be returned grouped by policy then by digest, and, within a group, in
the file's order, which is authoritative since the journal is append-only. Groups follow one another in
the order of their first line. A line whose `ts` is earlier than that of a previous line
of the same group MUST carry the `backdated` mark in `text` and `md`, and carry `"backdated": true`
in `json`.

#### Scenario: The same digest under two policies

- **GIVEN** a digest in `quarantine` in the journal of policy A
- **AND** the same digest in `placed-by-exception` in the journal of policy B
- **WHEN** it is returned in `text`
- **THEN** the two decisions are in two separate groups, each titled by its policy

#### Scenario: An exception added after the fact and backdated

- **GIVEN** a group whose last line in the file carries a `ts` earlier than the previous
  line
- **WHEN** it is returned in `text`
- **THEN** that line stays last and carries the `backdated` mark

### Requirement: Filtering by state and by date

`--state` SHALL accept a comma-separated list of states and keep only the lines whose
`state` is one of them; any state is accepted, including a state that `uske` does not write.
`--since` SHALL accept a `YYYY-MM-DD` date, read as a UTC day, and keep only the lines
whose `ts` falls on that day or later. A malformed date is a usage error (code 2) whose
message gives the expected form, `YYYY-MM-DD`. The
filters MUST combine with each other and with `IMAGE`.

#### Scenario: The exceptions of a period

- **GIVEN** the `redis-7` fixture
- **WHEN** `uske decisions --state placed-by-exception,abandoned --since 2026-09-21` is run
- **THEN** the output contains the `abandoned` line of 2026-09-21 and the `placed-by-exception` line
  of 2026-10-09, and nothing else

#### Scenario: A malformed date

- **WHEN** `uske decisions --results <tmp> --since 21/09/2026` is run
- **THEN** the command exits with code 2

#### Scenario: Nothing matches

- **GIVEN** the `redis-7` fixture
- **WHEN** `uske decisions --state direct-placement` is run
- **THEN** the command exits with code 0 and the JSON output is `[]`

### Requirement: Three formats, JSON by default

The default output MUST be a JSON array of the kept lines, as they are in the journal, each
with an added `policy` key. `--format text` SHALL return each decision with its UTC timestamp,
its state, its reason, its ruleset, its report, and each key that `uske` does not write, in the
form `key: value` in the file's order, `arbitration` included, without this change setting its
vocabulary. The state MUST always be returned with its reason, which removes the ambiguity of `quarantine`
(SDR-0016); a missing reason is returned as `—`. A line whose state is not one of the four that
`uske` writes, or whose reason is `uske/reopened`, and which carries no `arbitration`, MUST be
marked `no arbitration`.

#### Scenario: Text on the fixture

- **GIVEN** the `redis-7` fixture
- **WHEN** `uske decisions docker.io/library/redis:7.2.8 --format text` is run
- **THEN** the output is identical to the expected file of the `text` golden test
- **AND** it contains `cao-data` and the reason for the exception

#### Scenario: A reopening without an arbiter

- **GIVEN** an `inconclusive` line with reason `uske/reopened` and no `arbitration`
- **WHEN** it is returned in `text`
- **THEN** it carries the `no arbitration` mark

### Requirement: The Markdown carries a Mermaid timeline and the full table

`--format md` SHALL return, for each group, a title that names the policy and the reference,
the digest as code, a ```` ```mermaid ```` block of type `timeline` made of one section per
screening and per state, in the file's order: the section carries the screening, `run <id>`
(SDR-0018), or, for a line without `run` (written before SDR-0018, or by hand), its UTC minute
`YYYY-MM-DD HH:MM`; its period carries the state, its events the reasons. Each section SHALL
take the colour of its state in the SNCF Holding palette (WCS design tokens): direct placement
`vert-500` (success), transformation required `ambre-500` (warning), quarantine
`critical-500` (critical), inconclusive `neutral-600`, placement by exception `bleu-800`
(information), abandonment `neutral-900`, any other state `parme-500`; the label is dark on a
light fill, white otherwise,
set by an `%%{init}%%` directive; beyond twelve sections, Mermaid reuses its colours. Then comes
a Markdown table of the `text` format's columns, `run` included, returned as a link when it is a URL.
In the
Mermaid block, title included, `#` then `%`, `:` and `;` MUST be replaced by their entities
(`#35;`, `#37;`, `#58;`, `#59;`) and any `\r` or `\n` by a space. In the table, `|` MUST
be escaped and any `\r` or `\n` replaced by a space; in the title and in the
`text` format, any `\r` or `\n` of a value MUST also become a space, so that a line written by
hand cannot forge a fake line or a fake title. The `report` SHALL be returned there as code;
an absolute path, on the volume, SHALL be followed by `(volume uske-results)`: the reader of the ticket
cannot open it, they must know where it is. A relative path names a file stored next to
the journal, in a results repository, and is returned without a suffix.

#### Scenario: Markdown on the fixture

- **GIVEN** the `redis-7` fixture
- **WHEN** `uske decisions docker.io/library/redis:7.2.8 --format md` is run
- **THEN** the output is identical to the expected file of the `md` golden test

#### Scenario: One column per screening

- **GIVEN** two lines of the same digest written by run `https://ci.example/runs/41`, one
  by run `wf-abc`, and one without `run`
- **WHEN** they are returned in `md`
- **THEN** the timeline has three periods: `run 41` with the two decisions, `run wf-abc`, then
  the UTC minute of the line without `run`
- **AND** the `run` column of the table carries `[41](https://ci.example/runs/41)` and `wf-abc`

#### Scenario: Characters that break the rendering

- **GIVEN** a decision whose reference contains `:` and whose reason contains `:`, `#`,
  `;`, `%%`, `|` and a line break
- **WHEN** it is returned in `md`
- **THEN** the output is identical to the expected file of the escaping golden test

### Requirement: An unreadable journal is reported, never silenced

A journal line that is not a JSON object, that lacks `ts`, `digest` or `state`, one of whose
keys, or `ref`, `reason`, `ruleset`, `report`, `source` or `rebuilt` when it is
present, is not a string, whose `ts` is not exactly in the `%Y-%m-%dT%H:%M:%SZ` format (zeros included), that contains
`NaN` or `Infinity`, or that already carries a `policy` key, MUST make
the command fail with `error:`, the file and the line number on the error output, and
code 1; so MUST a journal unreadable as a file (permissions, an encoding other than UTF-8), with its
path. Lines are split on `\n` only: a U+2028 in a value does not split the
line. The command MUST NOT return a partial output that would let the journal be taken as complete.

#### Scenario: A corrupt line

- **GIVEN** a journal whose third line is not JSON
- **WHEN** `uske decisions --results <dir>` is run
- **THEN** the error output names that file and line 3
- **AND** the command exits with code 1 without writing anything on the standard output

#### Scenario: A reference that is not text

- **GIVEN** a journal one of whose lines carries `"ref": null`
- **WHEN** `uske decisions --results <dir> --format md` is run
- **THEN** the error output names that file, that line and the `ref` key, and the command exits
  with code 1 without writing anything on the standard output

#### Scenario: A line written by hand without a valid timestamp

- **GIVEN** a journal one of whose lines carries `"ts": "2026-10-09T09:00:00+02:00"`
- **WHEN** `uske decisions --results <dir>` is run
- **THEN** the error output names that file and that line, and the command exits with code 1
