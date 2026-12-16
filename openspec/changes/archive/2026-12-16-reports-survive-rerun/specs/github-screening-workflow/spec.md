## RENAMED Requirements

- FROM: `### Requirement: The reports go into an archive attached to the run`
- TO: `### Requirement: The cited reports are committed with the line that cites them`

## MODIFIED Requirements

### Requirement: The journal lives on a dedicated branch of the calling repository

The workflow SHALL read and write the journal on the `journal-branch` branch of the calling repository,
checked out as `uske`'s results directory before the screening, outside the calling
repository's workspace. If the branch is missing, the workflow SHALL create it as an orphan, with an
empty commit. The workflow MUST NOT write to any other branch.

#### Scenario: First run

- **GIVEN** a repository without an `uske-journal` branch
- **WHEN** the workflow screens a policy one of whose digests is due
- **THEN** the `uske-journal` branch exists, with no common ancestor with the default branch
- **AND** it carries the policy's journal and the reports its lines cite

#### Scenario: Two simultaneous first runs

- **GIVEN** a repository without an `uske-journal` branch, and two runs that create it at the same time
- **WHEN** the second one's creation push is refused because the branch now exists
- **THEN** the second throws away its local root, clones the first one's branch, and goes on with its screening
- **AND** if the branch still does not exist, it fails before placing anything

#### Scenario: A digest already decided

- **GIVEN** an `uske-journal` branch whose journal already carries a decision for a digest
- **WHEN** the workflow screens the same policy, and the plan carries the same digest
- **THEN** the judge is not called for that digest

#### Scenario: The default branch stays intact

- **GIVEN** a repository whose `main` is protected
- **WHEN** the workflow screens a policy
- **THEN** `main` receives no commit, and the run succeeds

#### Scenario: A calling repository that holds a `results/` directory

- **GIVEN** a calling repository that tracks a `results/` directory on its default branch
- **WHEN** the workflow screens a policy
- **THEN** the journal branch is checked out without colliding with that directory, and the screening takes place

### Requirement: The journal is pushed before the next placement, and again at the end

After each journal write, the workflow SHALL commit the policy's journal and the
policy's reports, then push them to `journal-branch`. If the push is refused, it SHALL
retry on a rebase, three times at most. A failure beyond that MUST stop the policy, placing
nothing more, and make the job fail. At the end of the job, whether the screening succeeded or not, the
workflow SHALL commit and push the policy's journal and reports again, and MUST
make the job fail if this last push fails.

#### Scenario: A concurrent push

- **GIVEN** another run that pushed another policy's journal between two writes
- **WHEN** the workflow pushes its journal
- **THEN** the push succeeds after a rebase, and both journals are on the branch

#### Scenario: The push fails before a placement

- **GIVEN** a `journal-branch` branch the token cannot push to
- **WHEN** the screening writes its first verdict line
- **THEN** the job fails, and the placer received no `--apply-plan`

#### Scenario: The push fails after a placement

- **GIVEN** a placement done, and a push of the `placed` line refused by the hook
- **WHEN** the job ends
- **THEN** the final step pushes the journal again, and the `placed` line is on the branch
- **AND** if that last push fails too, the job fails

### Requirement: The cited reports are committed with the line that cites them

The workflow SHALL commit the reports that `uske` kept for the policy under
`reports/<metadata.name>/`, on `journal-branch`, in the commit that carries the first line that
cites them, at the exact path it cites. It MUST NOT commit another policy's reports.
It SHALL also publish those the run wrote, and only those, as an archive
attached to the run, named after the policy's `metadata.name`, even when the job fails, with the retention of the
`report-retention-days` input.

#### Scenario: A refusal

- **GIVEN** a policy one of whose digests is refused
- **WHEN** the run ends
- **THEN** the `journal-branch` branch carries the report cited by the refusal line, at the exact path
  it cites, `sha256:` included, in the commit that carries that line
- **AND** the run's archive contains it at the same path

#### Scenario: A re-run job

- **GIVEN** a first attempt that pushed a refusal line and its report
- **WHEN** the job is re-run, and GitHub deletes the first attempt's archive
- **THEN** the report cited by the line stays on the branch

#### Scenario: The archive does not copy the branch

- **GIVEN** a `journal-branch` branch that already carries the reports of a previous run
- **WHEN** the run judges a new digest
- **THEN** the run's archive contains only that digest's report

#### Scenario: A branch created before this change

- **GIVEN** a `journal-branch` branch whose `.gitignore` excludes `reports/`
- **WHEN** the workflow pushes a line that cites a report
- **THEN** the report is committed all the same

#### Scenario: A failure after a judgment

- **GIVEN** a judge that returned its report, then a placer that fails
- **WHEN** the job fails
- **THEN** the final step commits and pushes the report, and the archive is published all the same
