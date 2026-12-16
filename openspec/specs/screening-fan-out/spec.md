# screening-fan-out Specification

## Purpose
What the screening spread across the cluster guarantees: one child Workflow per policy, all
judged on the same commit, the same epoch and the same `run`; no shared volume, the work going
through artifacts; a decision made durable before the placement it allows; a merge that alone writes the
journal, can be replayed, and leaves the last word to a verdict written by hand; and a failure that stays
within its policy and shows.

## Requirements

### Requirement: One policy, one child Workflow

A screening's Workflow SHALL list the policies, then create, for each one, a child
Workflow from the `uske-policy` `WorkflowTemplate`, which holds the steps of a policy as
before this change, each in its tool's image, with the judgments spread by
digest. The child SHALL carry its policy's name in a label and the parent as
owner: deleting the parent deletes its children. A child SHALL be able to be resubmitted alone,
with the parameters the parent passed to it.

#### Scenario: Three policies

- **GIVEN** a repository of three active policies
- **WHEN** a screening runs
- **THEN** three child Workflows exist, each with its policy's label and the parent as
  owner

#### Scenario: Replaying a policy

- **GIVEN** a failed child
- **WHEN** the platform owner resubmits it with the same parameters
- **THEN** only that policy is replayed, its lines join its journal, and the journal of the
  others is unchanged

### Requirement: One screening, one commit, one epoch, one name

The parent SHALL set, once per screening, the commit of the policy repository, the epoch of the
remediation orders and the `run` identifier written on the journal lines; it SHALL pass these
three values to each child. Each child MUST check the repository out at that commit, not at the head of
its branch.

#### Scenario: The repository moves during the screening

- **GIVEN** a screening whose parent set commit C
- **WHEN** a commit D is pushed before the last child checks the repository out
- **THEN** that child judges with the policies and playbooks of C

#### Scenario: A screening's lines can be recognized

- **GIVEN** a screening of two policies
- **WHEN** their journals are read
- **THEN** all the lines written by that screening carry the same `run`, the parent's name

### Requirement: No shared volume between the pods of a screening

No pod of a child Workflow MUST mount a persistent volume or a volume that another
pod mounts. What passes from one step of the child to the next SHALL go through Argo artifacts,
in the artifact repository the overlay declares. The parent SHALL mount only its ephemeral working
volume (`volumeClaimTemplates`), for the repository checkout, the list of policies and the import.
No template MUST mount `uske-results`: the journal and the reports SHALL live under the
S3 prefix the overlay declares.

#### Scenario: Rendering the manifests

- **WHEN** `deploy/base` is rendered by kustomize
- **THEN** no template mounts `uske-results`, no `uske-policy` template declares a
  persistent volume, and the parent's only persistent volume is that of its
  `volumeClaimTemplates`
- **AND** no template writes the repository token in a URL

### Requirement: Two caps, set by the overlay

The number of children active at once and the number of judgments at once in a child SHALL be
two separate settings, set by the overlay. The base MUST set them to 1 and 1, and so MUST the
`kind` overlay.

#### Scenario: The base and the bench

- **WHEN** `deploy/base` and `deploy/kind` are rendered by kustomize
- **THEN** both caps are 1

### Requirement: A failure stays within its policy, and shows

A child's failure MUST NOT prevent the parent from creating or waiting for the other children. The parent
SHALL end in failure if at least one child ended in failure or error, and SHALL name those
policies in its output. A child SHALL keep today's behaviour: an inconclusive verdict
is a business outcome, and a failed apply lets what was kept be judged and promoted,
then makes the child fail.

#### Scenario: One policy in three fails

- **GIVEN** three policies, the apply of the second of which fails
- **WHEN** the screening runs
- **THEN** the first and the third are carried through to their placement, and their lines are
  in the journal
- **AND** the parent ends in failure and its output names the second policy

### Requirement: A child reads and writes its policy's journal under the S3 prefix

Each child SHALL read and write the journal of its own policy only under the S3 prefix the overlay
declares, through the segment writing of `journal-storage`, and copy there the reports it cites.
Its steps (`pending`, `record`, `approve`) SHALL read that journal as it is at the time of
reading. No archive of lines is produced.

#### Scenario: A first-gate decision weighs on the approval

- **GIVEN** a due source, judged sound in the child
- **WHEN** the child's `approve` step reads its policy's journal
- **THEN** it sees the verdict `record` just wrote there, and hands the operation back to the placer

### Requirement: The parent imports the lines written by hand before creating the children

The parent's first step, after setting the commit, SHALL run `uske import` on the repository
checked out at that commit. An import that fails MUST make the parent fail before it creates a child:
no child judges without the approved closures.

#### Scenario: A failed import

- **GIVEN** a storage unreachable at the time of the import
- **WHEN** the `CronWorkflow` starts a screening
- **THEN** the parent fails before creating a child, and its output names the import

### Requirement: A decision is in the journal before the placement it allows

The placer MUST NOT receive `--apply-plan` or `promote` before the verdict lines that
approve that operation are written to the journal, under the S3 prefix. An unreachable storage,
or a refused write, MUST make the child fail before any placement.

#### Scenario: The storage refuses the write

- **GIVEN** a child whose `record` step cannot write its policy's journal
- **WHEN** the child goes on
- **THEN** the `place` step does not start, and the child ends in failure

### Requirement: One Workflow per policy at a time

Two Workflows MUST NOT work at the same time on the same policy: the child's per-policy lock
SHALL apply across all the screenings of the namespace, and the `CronWorkflow`
SHALL forbid two simultaneous screenings. These locks are the only guarantee that a journal has
only one writer: the segment writing of `journal-storage` does not refuse a second writer.

#### Scenario: A policy replayed by hand during a screening

- **GIVEN** a child of policy P running in a screening
- **WHEN** the platform owner resubmits a child of P
- **THEN** the second waits for the first to end before its first step
