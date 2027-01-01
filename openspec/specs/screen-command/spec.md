# screen-command Specification

## Purpose
What `uske screen` guarantees to whoever conducts a screening outside the cluster: the same decisions as
the workflow, in the same order, in one command; the journal written before any placement; `regis` and
`knock` called by their command line; a policy name that never names a path; and
exit codes that tell a business outcome from a failure.

## Requirements

### Requirement: A whole screening in one command, in the workflow's order

`uske screen` SHALL conduct, for each policy of `--policies` (or the single policy of
`--policy`), in this order: prepare the policy, have the placer write its plan, have
each digest still due judged, record these verdicts, approve the plan minus the refusals, record
the approval's lines, have the approved plan applied (with the transit when the plan carries
a remediation order), record the placements, then, if there are held images: have them
judged, record, approve, have the sound ones promoted and record the promotions. Last, whatever the
plan held, it SHALL replay a changed playbook on the images already placed, record the decisions,
have the placer sign the verdicts due and record them. Each step
MUST produce the same journal lines as the step subcommand of the same name, `ts` aside.
Policies SHALL be handled one after the other, in the order of `uske list`.

#### Scenario: A sound copy

- **GIVEN** a policy whose plan carries a copy, and a judge that returns `direct-placement`
- **WHEN** `uske screen --policy <file>` is run
- **THEN** the journal gains the digest's verdict line, then its placement line
- **AND** the placer received `reconcile --apply-plan` with a plan that contains the operation

#### Scenario: The same lines as the steps

- **GIVEN** the same plans, reports and lists of held images, written by fake tools
- **WHEN** a screening is conducted once by `uske screen`, once by the step subcommands
  in the workflow's order, each on an empty journal
- **THEN** both journals carry the same lines, in the same order, `ts` keys aside

#### Scenario: A source to repair

- **GIVEN** a source refused on a repairable rule, a plan that declares the operation
  rebuilt, and `--transit transit`
- **WHEN** `uske screen` is run
- **THEN** the placer receives `--stage-to transit`, the held image is judged by its own
  digest, and it is promoted only on `direct-placement`

#### Scenario: An unknown track

- **GIVEN** a policy whose track has no playbook
- **WHEN** `uske screen` is run
- **THEN** the judge is not called, and each due digest is recorded `inconclusive`, reason
  `uske/unknown-track`

### Requirement: The journal is written before any placement that depends on it

`uske screen` MUST NOT ask the placer to apply or promote an operation before the
verdicts that approve it are written to the journal. A journal write that fails MUST stop
the policy before its placement.

#### Scenario: The journal cannot be written

- **GIVEN** a read-only `--results` directory
- **WHEN** `uske screen` is run on a policy one of whose digests is sound
- **THEN** the placer receives no `--apply-plan`, and the command exits with code 1

### Requirement: Both tools are called by their command line

`uske screen` SHALL run the judge through the `regis` command and the placer through the `knock` command,
looked up on the `PATH`. `USKE_REGIS_CMD` and `USKE_KNOCK_CMD`, when set, SHALL
each replace the name of its command with a prefix, split as a POSIX shell would and
run without a shell, to which the arguments are added. The paths passed to the tools are those `uske`
sees. A command that cannot be found MUST make `uske screen` fail with `error:`, the name of the
command and code 1, before any journal write and any placement. `uske` reads nothing
else from the tool than its output files and its exit code.

#### Scenario: A docker prefix

- **GIVEN** `USKE_REGIS_CMD="docker run --rm -v /w:/w regis:1"`
- **WHEN** `uske screen` has a digest judged
- **THEN** the process run is `docker` with the arguments `run --rm -v /w:/w regis:1 analyze …`

#### Scenario: The placer is missing

- **GIVEN** a `PATH` without `knock` and `USKE_KNOCK_CMD` not set
- **WHEN** `uske screen` is run
- **THEN** the error output carries `error:` and `knock`, the command exits with code 1
- **AND** the journal is not changed

### Requirement: Re-judgments are signed through a command of their own

`uske screen` and `uske renew` SHALL run `sign-verdicts` through `USKE_KNOCK_SIGN_CMD` only, split
like the other prefixes. They MUST NOT fall back on `USKE_KNOCK_CMD`, which holds the admission
key. Without the variable, a policy with a verdict due SHALL record its decisions, sign nothing,
name what to configure and fail. A value equal to `USKE_KNOCK_CMD` MUST fail the command before any
journal write.

#### Scenario: No key for the re-judgments

- **GIVEN** a placed image whose replay leaves a verdict due, and `USKE_KNOCK_SIGN_CMD` not set
- **WHEN** `uske screen` is run
- **THEN** the decision is in the journal, no verdict is signed, and the error output names
  `USKE_KNOCK_SIGN_CMD`
- **AND** the command exits with code 1, and the verdict stays due

#### Scenario: No verdict due

- **GIVEN** `USKE_KNOCK_SIGN_CMD` not set, and no verdict due
- **WHEN** `uske screen` is run
- **THEN** the screening goes on as with it

### Requirement: Judging without recording or placing

With `--judge-only`, `uske screen` SHALL have each due digest planned and judged, and write
on the standard output the verdict lines it would have recorded. It MUST NOT write to the
journal, nor call the placer other than for `--plan-out`, nor run the after-write
hook.

#### Scenario: A pull request

- **GIVEN** a policy one of whose digests is due
- **WHEN** `uske screen --judge-only` is run
- **THEN** the standard output carries that digest's verdict line
- **AND** the journal is unchanged, and the placer received only `reconcile --plan-out`

### Requirement: A hook after each journal write

When `USKE_AFTER_RECORD` is set, `uske screen` SHALL run that command, through the shell,
after each step that added at least one line to the journal, and before the next step. It
SHALL pass it in its environment:

- `USKE_POLICY`, the name of the policy;
- `USKE_RESULTS`, the journal's directory;
- `USKE_STEP`, the step that just wrote. Its values are `record` for the verdicts of the
  first gate, `record-approve` for the approval's lines, `record-applied` after
  the apply, `record-held` for the verdicts of the second gate and `record-promoted` after the
  promotion.

A non-zero exit code MUST stop the policy without any further placement, and make
`uske screen` exit with code 1 once the other policies are handled.

#### Scenario: Committing the journal before placing

- **GIVEN** a `USKE_AFTER_RECORD` that writes the time and `USKE_POLICY` to a witness file
- **WHEN** `uske screen` records a policy's verdicts, then has it applied
- **THEN** the witness file carries the policy's name before the placer receives
  `--apply-plan`

#### Scenario: The hook knows which step calls it

- **GIVEN** a `USKE_AFTER_RECORD` that appends `USKE_STEP` to a witness file
- **AND** a policy one of whose sources is repaired, judged sound at the second gate, then promoted
- **WHEN** `uske screen` handles that policy
- **THEN** the witness file carries, in this order, `record`, `record-held` and `record-promoted`
- **AND** no other step, since neither the approval nor the apply wrote a line

#### Scenario: A source to repair without a transit

- **GIVEN** a `USKE_AFTER_RECORD` that appends `USKE_STEP` to a witness file
- **AND** a source refused on repairable rules, and no `--transit`
- **WHEN** `uske screen` handles that policy
- **THEN** the witness file carries `record`, then `record-approve`, the step that records the source
  `inconclusive` (`uske/no-transit`)

#### Scenario: The hook fails

- **GIVEN** `USKE_AFTER_RECORD=false`
- **WHEN** `uske screen` records a policy's verdicts
- **THEN** the placer receives no `--apply-plan` for that policy
- **AND** the command exits with code 1

### Requirement: A business outcome is not a failure

`uske screen` SHALL exit with code 0 when each policy was conducted to the end,
whatever its verdicts, `rejected` and `inconclusive` included. A judge that fails SHALL
give an `inconclusive` verdict, not a failure. An apply or a promotion that fails MUST
NOT prevent judging or promoting what the placer held despite it, nor conducting the
next policies; `uske screen` SHALL then exit with code 1. The command SHALL write
on the standard output one JSON object per policy: its name, the number of digests judged,
approved, ordered, promoted, and its outcome, `ok` or `failed`.

#### Scenario: A rejection

- **GIVEN** a policy whose only due digest is refused on a critical rule that is not
  repairable
- **WHEN** `uske screen` is run
- **THEN** the command exits with code 0 and the journal carries a `rejected` line

#### Scenario: One policy breaks, the next one goes through

- **GIVEN** two policies, the apply of the first of which fails
- **WHEN** `uske screen --policies <directory>` is run
- **THEN** the second is conducted to its placement
- **AND** the command exits with code 1, and the first one's object carries `failed`

### Requirement: The report outlives the command

For each judged digest, `uske screen` SHALL copy the JSON, HTML and Markdown reports that the judge
wrote under `--results`, at `reports/<policy>/<digest>/<name>.<ext>`, before writing the line
that cites them. `<name>` is set by `journal-storage` (*A report is named after its judgment*).

The line SHALL cite the Markdown if it exists, else the HTML, else the JSON, by a path relative to
`--results`.

#### Scenario: A report cited by a relative path

- **GIVEN** a judge that writes `report.json`, `report.html` and `report.md`
- **WHEN** `uske screen` records the verdict of digest `sha256:abc…` of policy `p`
- **THEN** `reports/p/sha256:abc…/<sha256 of report.json>.md` exists under `--results`, and the line
  carries that path as `report`

#### Scenario: A digest judged again under the same epoch

- **GIVEN** an `inconclusive` line on `sha256:abc…` that cites a report
- **WHEN** `uske screen` judges `sha256:abc…` again with the same `--epoch` and the same `--run`,
  and the judge writes another report
- **THEN** the file cited by the first line keeps its content
- **AND** the new line cites the report of its own judging

### Requirement: A policy name never names a path

A policy's `metadata.name` names files (journal, reports, work) and the label of
its child Workflow: it MUST be a DNS-1123 subdomain of 63 characters at most:
lowercase letters, digits, `-` and `.`, starting and ending with an alphanumeric. A policy whose name
is not one MUST be refused when read: reported `skipped:` by `--policies`, as `error:`
and code 1 by `--policy`. No path built from a name or a digest MUST
leave `--work` or `--results`.

#### Scenario: A name that climbs the tree

- **GIVEN** a policy named `../x`, and a witness directory next to `--work`
- **WHEN** `uske screen --policy <file>` is run
- **THEN** the command exits with code 1, the witness directory is intact, and no tool is
  called
