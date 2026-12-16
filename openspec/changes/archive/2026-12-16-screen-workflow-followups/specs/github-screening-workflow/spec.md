## MODIFIED Requirements

### Requirement: The journal lives on a dedicated branch of the calling repository

The workflow SHALL read and write the journal on the `journal-branch` branch of the calling repository,
checked out as `uske`'s results directory before the screening, outside the calling
repository's workspace. If the branch is missing, the workflow SHALL create it as an orphan, with no other
file than a `.gitignore` that excludes `reports/`. The workflow MUST NOT write to any other
branch.

#### Scenario: First run

- **GIVEN** a repository without an `uske-journal` branch
- **WHEN** the workflow screens a policy one of whose digests is due
- **THEN** the `uske-journal` branch exists, with no common ancestor with the default branch
- **AND** it carries the policy's journal, and no report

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

- **GIVEN** a calling repository whose default branch holds a `results/` directory
- **WHEN** the workflow screens a policy
- **THEN** the journal branch is checked out or created, and the screening takes place

## ADDED Requirements

### Requirement: The grype database is shared from one run to the next, even after a failure

The workflow SHALL keep the grype database in the Actions cache, one per UTC day. When the
day's cache is missing, it SHALL download it once and save it before the screening, so that a
screening that fails does not lose the downloaded database.

#### Scenario: A screening that fails

- **GIVEN** a run without the day's cache, whose screening fails
- **WHEN** a second run of the same day starts
- **THEN** it restores the database from the cache, without downloading it
