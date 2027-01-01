# rebuild-gate Specification

## Purpose
What a screening guarantees about an image that the placer builds: it is held in a
transit and judged by its own digest before any destination, promoted only on a
direct placement, and its rebuild is attempted only once per source digest when it
is refused. Each of these decisions is recorded in the journal, which only moves forward.

## Requirements

### Requirement: An image is placed on its verdict only if the report accepts it

An image SHALL be `direct-placement` only when the judge's report concludes `accepted`. On
`refused`, the `id` of the tier reached SHALL tell `remediation-required` from `rejected`; any other
`id` is `rejected`. An `inconclusive`, missing or unknown conclusion SHALL be `inconclusive`. An
image a person places by exception does not go through this requirement. A playbook without an
accepting tier MUST be refused before anything is judged.

#### Scenario: The report does not accept the image

- **GIVEN** a report whose tier is `direct-placement` and whose conclusion is not `accepted`
- **WHEN** the verdict is read
- **THEN** the image is not placed

#### Scenario: A report without a conclusion

- **GIVEN** a report that carries no conclusion
- **WHEN** the verdict is read
- **THEN** the image is recorded `inconclusive`, and nothing is placed

### Requirement: A source to repair is handed back to the placer only if it says it will rebuild it

The screening MUST NOT hand back to the placer an operation whose source digest is in
`remediation-required`, unless the placer's plan declares that this operation will be
rebuilt and the screening named a transit at filtering. An operation that the plan does not declare rebuilt MUST be held to be a
copy. A source in `direct-placement` is still handed back, rebuilt or not. `uske` never infers
by itself, from the policy, what will be rebuilt.

#### Scenario: A source to repair, that the placer will rebuild

- **GIVEN** a source digest whose last state in the journal is `remediation-required`
- **AND** a plan whose operation on that digest is declared rebuilt
- **WHEN** the plan is filtered
- **THEN** the operation is in the plan handed back to the placer

#### Scenario: A source to repair, that the placer would copy

- **GIVEN** a source digest whose last state in the journal is `remediation-required`
- **AND** a plan whose operation on that digest is declared not rebuilt
- **WHEN** the plan is filtered
- **THEN** the operation is removed from the plan handed back to the placer

#### Scenario: A plan that says nothing about the rebuild

- **GIVEN** a source digest whose last state in the journal is `remediation-required`
- **AND** a plan written by a placer that does not declare what it rebuilds
- **WHEN** the plan is filtered
- **THEN** the operation is removed from the plan handed back to the placer

#### Scenario: A screening that names no transit

- **GIVEN** a source digest whose last state in the journal is `remediation-required`
- **AND** a plan whose operation on that digest is declared rebuilt
- **WHEN** the plan is filtered without a transit being named
- **THEN** the operation is removed from the plan handed back to the placer

#### Scenario: A sound source on a policy that rebuilds

- **GIVEN** a source digest whose last state in the journal is `direct-placement`
- **AND** a plan whose operation on that digest is declared rebuilt
- **WHEN** the plan is filtered
- **THEN** the operation is in the plan handed back to the placer

### Requirement: Everything the placer builds is held in the transit

At each apply of a plan, for any policy, the screening SHALL name to the placer a
transit in which to hold what it builds, and ask it for the list of held images. The screening
MUST NOT apply a plan without a transit: a deployment that declares none places nothing. A
copied image is not held: its layers are those of the source already judged.

#### Scenario: A policy that rebuilds

- **GIVEN** a policy that declares a transformation, and an approved operation
- **WHEN** the filtered plan is applied
- **THEN** the built image is in the transit and is in the list of held images
- **AND** the destination is unchanged

#### Scenario: A policy on the copy path

- **GIVEN** a policy that declares no transformation, and an approved operation
- **WHEN** the filtered plan is applied
- **THEN** the image is placed in its destination as before this change
- **AND** the list of held images is empty, and nothing is promoted

#### Scenario: A deployment without a transit

- **GIVEN** a deployment whose placer registry list does not declare the named transit
- **WHEN** a non-empty filtered plan is applied
- **THEN** the apply fails, and no image is placed or held

### Requirement: A held image reaches its destination only on its own verdict

Each held image still due a decision SHALL be judged by its own digest, in the
transit, with the playbook that the policy's track calls for. The file handed back to the placer
for promotion MUST NOT name a held image whose last state is not
`direct-placement`. A missing, unreadable or inconclusive verdict counts as a refusal to promote.

#### Scenario: The rebuild repaired

- **GIVEN** a held image whose verdict is `direct-placement`
- **WHEN** the list of held images is filtered
- **THEN** its entry is in the file handed back to the placer for promotion

#### Scenario: The rebuild was not enough

- **GIVEN** a held image whose verdict is `remediation-required` or `rejected`
- **WHEN** the list of held images is filtered
- **THEN** its entry is removed from the file handed back to the placer
- **AND** the destination is unchanged

#### Scenario: The judge does not conclude

- **GIVEN** a held image whose judging fails or returns no readable verdict
- **WHEN** the list of held images is filtered
- **THEN** its entry is removed from the file handed back to the placer

#### Scenario: A held image already decided

- **GIVEN** a held image whose digest already carries a decided state in the journal
- **WHEN** the held images still due are listed
- **THEN** it is not among them, and the judge is not called for it

### Requirement: A held image's verdict is recorded, with the source it comes from

Each judged held image SHALL leave a line in the journal, under its own digest, with the
keys of any decision line (date, reference, state, ruleset, reason, report) and a
`source` key that carries its source's digest. This line is appended and never rewritten. The
report it names MUST outlive the screening.

#### Scenario: Starting from the source to find the rebuilt image

- **GIVEN** a journal where a held image was judged
- **WHEN** a person looks for the lines whose `source` key is the source's digest
- **THEN** they find the held image's line, its state, its reason and its report

#### Scenario: Replaying the second gate

- **GIVEN** a screening whose held images have already been recorded
- **WHEN** the recording step is replayed on the same lines
- **THEN** no line is added to the journal

### Requirement: A refused rebuild closes its source, and is attempted only once

When a held image receives a decided verdict other than `direct-placement`, the screening SHALL
append to the journal, after the held image's line, a line on the source digest:
`state: rejected`, `reason: uske/rebuild-refused`, the source's reference, the ruleset
that judged the held image, its report, and a `rebuilt` key that carries its digest. A source
closed this way MUST NOT be handed back to the placer nor judged again at later screenings, as long
as the playbook its closing line names is the one the policy's track names, whatever lines are replayed: the journal MUST NOT accept a line whose date precedes the last
line of the same digest. This closure says that the rebuild was refused; it is not a
rejection pronounced by the judge on the source. An inconclusive verdict closes nothing: the source
stays approvable.

#### Scenario: The refusal is written twice

- **GIVEN** a held image whose verdict is `remediation-required` or `rejected`
- **WHEN** that verdict is recorded
- **THEN** the journal gains the held image's line, then a `rejected` line with reason
  `uske/rebuild-refused` on the source digest

#### Scenario: The next screening does not try again

- **GIVEN** a source digest closed by a `uske/rebuild-refused` line
- **AND** a plan that again carries a rebuilt operation on that digest, under the same playbook
- **WHEN** the next screening runs
- **THEN** the judge is not called for that digest, and the operation is removed from the plan handed back
  to the placer

#### Scenario: The first-gate line is replayed after the closure

- **GIVEN** a source digest closed by a `uske/rebuild-refused` line
- **WHEN** the first-gate recording step is replayed, with the source's original
  line
- **THEN** no line is added on the source digest, which stays closed

#### Scenario: A sound source whose rebuild is refused

- **GIVEN** a source digest in `direct-placement`, one variant of which is copied and another
  rebuilt
- **WHEN** the held image of the rebuilt variant is refused
- **THEN** the source is closed by a `uske/rebuild-refused` line
- **AND** the copy already placed stays in service

#### Scenario: An inconclusive verdict is replayed

- **GIVEN** a held image whose verdict is `inconclusive`
- **WHEN** that verdict is recorded, then the next screening runs
- **THEN** no line is written on the source digest
- **AND** the operation on that source is handed back to the placer again

#### Scenario: A rule the judge could not read closes nothing

- **GIVEN** a held image for which no critical rule fails, and one rule stayed
  incomplete
- **WHEN** that verdict is recorded
- **THEN** the held image is recorded `inconclusive`, with that rule as the reason
- **AND** no line is written on the source digest

#### Scenario: A successful repair closes nothing

- **GIVEN** a held image whose verdict is `direct-placement`
- **WHEN** that verdict is recorded
- **THEN** the journal gains only the held image's line

### Requirement: Attempts without a verdict are bounded, and a line reopens a source

The screening MUST NOT hand back to the placer a rebuilt operation whose source digest already counts
three inconclusive held-image lines, written since the last line on that
source digest. It then writes nothing. A held image judged sound does not count. A `state: inconclusive`, `reason: uske/reopened` line appended on a
source digest SHALL make it due again, whether it was closed or bounded, and reset the
count to zero.

#### Scenario: The judge stays silent three screenings in a row

- **GIVEN** a source digest three successive held images of which received `inconclusive`
- **WHEN** the next screening's plan is filtered
- **THEN** the operation on that source is removed from the plan handed back to the placer
- **AND** no line is written on the source digest

#### Scenario: Three repaired variants do not exhaust their source

- **GIVEN** a source digest three held images of which received `direct-placement`
- **WHEN** a plan again carries a rebuilt operation on that source
- **THEN** the operation is handed back to the placer

#### Scenario: Reopening a closed source

- **GIVEN** a source digest closed by a `uske/rebuild-refused` line
- **WHEN** an `inconclusive` line with reason `uske/reopened`, dated at the time of the action, is appended on
  that digest
- **THEN** the next screening has it judged again
- **AND** if it comes out to repair, its rebuilt operation is handed back to the placer again

### Requirement: A decision is taken again when its playbook changes

A digest the placer plans or holds SHALL be judged again when `uske` took its last decision, a
closing line included, under another playbook than the one the policy's track names now. The
playbooks are compared by their content (`ruleset`). A placement line is not a decision. A
decision written by hand (an `arbitration`, a `ts_origin`, a state `uske` does not write, or a
decided state that names no playbook) MUST NOT be reopened by a playbook change.

#### Scenario: A relaxed playbook

- **GIVEN** a source `rejected` under one playbook, and a plan that carries it
- **WHEN** the playbook changes, or the policy names another track, and the image now passes
- **THEN** the next screening judges it, and it is placed

#### Scenario: The same refusal under the new playbook

- **GIVEN** a source `rejected` under one playbook
- **WHEN** the playbook changes and the source is `rejected` again
- **THEN** the journal gains a line with the new `ruleset`
- **AND** the following screening does not judge the source

#### Scenario: A refused remediation under a new playbook

- **GIVEN** a source closed by `uske/remediation-refused`
- **WHEN** the playbook changes and the source is still to repair
- **THEN** it is judged, then ordered repaired once more, and closed again if that image is refused

#### Scenario: A refused transform under a new playbook

- **GIVEN** a source closed by `uske/transformation-refused`, and a plan with the same transform version
- **WHEN** the playbook changes
- **THEN** the source is judged, then the image its transform builds

#### Scenario: A second transform version refused

- **GIVEN** a source closed by `uske/transformation-refused` under version v1, then a plan with v2
- **WHEN** the image v2 builds is refused too
- **THEN** the journal gains a closing line that names v2
- **AND** under the same playbook, neither version is built again

#### Scenario: A decision by hand

- **GIVEN** an `abandoned`, `placed-by-exception` or arbitrated `rejected` line on a digest
- **WHEN** the playbook changes
- **THEN** the judge is not called for that digest

### Requirement: A failure does not take down what succeeded

A failed operation MUST NOT prevent judging or promoting the images that the placer
held despite it. The screening of a policy one of whose applies or promotions failed
SHALL end in failure, so that the failure shows. A failure MUST NOT write a decision to the
journal: only a verdict writes one.

#### Scenario: One build breaks, the others are held

- **GIVEN** a filtered plan of two rebuilt operations, one of which fails at apply
- **WHEN** the screening goes on
- **THEN** the other's held image is judged and, if it is sound, promoted
- **AND** the policy's screening ends in failure

#### Scenario: A promotion fails

- **GIVEN** a held image in `direct-placement` whose promotion fails
- **WHEN** the screening ends, then the next one runs
- **THEN** no line was written on its source digest
- **AND** the operation on that source is handed back to the placer again

#### Scenario: No list of held images

- **GIVEN** a screening where the placer wrote no list of held images
- **WHEN** the held images still due are listed, then filtered
- **THEN** none is due, and the file handed back to the placer for promotion names nothing

### Requirement: A remediation is renewed on the tag it repaired

When the placer's plan marks an operation `remediated: true` (the destination tag it
replaces carries a remediation), the screening SHALL hand it back to the placer with a
remediation order under the screening's epoch, even if the source is in `direct-placement`. Without a named
transit, this operation MUST be removed from the plan handed back to the placer, and its source recorded
`inconclusive`, reason `uske/no-transit`: placing it without an order would undo the remediation. A source
that is refused, closed or whose attempts are exhausted stays removed, as without the mark. An operation
without the `remediated` key MUST be held to be unmarked. The screening never infers by itself,
from the destination, that a tag was repaired.

#### Scenario: An upstream fix on a repaired tag

- **GIVEN** a source in `direct-placement`, and a plan whose operation on that source carries
  `remediated: true`
- **WHEN** the plan is filtered with a named transit
- **THEN** the operation is in the plan handed back to the placer with `remediate: {epoch: <screening
  epoch>}`

#### Scenario: A repaired tag, without a transit

- **GIVEN** a source in `direct-placement`, and a plan whose operation on that source carries
  `remediated: true`
- **WHEN** the plan is filtered without a transit
- **THEN** the operation is removed from the plan handed back to the placer
- **AND** the journal gains an `inconclusive` line with reason `uske/no-transit` on the source

#### Scenario: A tag never repaired

- **GIVEN** a source in `direct-placement`, and a plan whose operation does not carry
  `remediated`
- **WHEN** the plan is filtered with a named transit
- **THEN** the operation is in the plan handed back to the placer, without a remediation order

#### Scenario: A repaired tag whose new source is refused

- **GIVEN** a source in state `rejected`, and a plan whose operation on that source carries
  `remediated: true`
- **WHEN** the plan is filtered with a named transit
- **THEN** the operation is removed from the plan handed back to the placer

### Requirement: A changed playbook reaches the images already placed

Each screening of a policy SHALL replay the track's current playbook on every placed image last
decided under another one, from the report kept of its last judgment, without a new analysis. It
SHALL record one decision per image, which keeps the date of the findings, and have the placer sign
the new verdict on the placed digest: `PASSED` for `direct-placement`, `FAILED` for any other
conclusive state. A replay that leaves a critical rule unfinished MUST NOT change the verdict in
force, unless another critical rule failed under a refusing tier: the verdict is then `FAILED`. An
image a person decided on MUST be left alone. A signature that failed SHALL be due again at the next
screening. The verdict MUST be signed with a key that is not the admission's. Without such a key,
nothing is signed, the screening says what to configure, and the verdict stays due.

#### Scenario: A placed image that no longer passes

- **GIVEN** an image placed under a playbook, and a changed playbook that refuses it
- **WHEN** the next screening runs
- **THEN** the judge analyzes no image
- **AND** the journal gains a decision under the new playbook, and a `FAILED` verdict is signed on
  the placed digest

#### Scenario: Nothing changed

- **GIVEN** placed images all replayed and signed under the current playbook
- **WHEN** a screening runs
- **THEN** it replays nothing, signs nothing and records nothing

#### Scenario: The kept report is missing

- **GIVEN** a placed image whose kept report is gone, and a changed playbook
- **WHEN** the next screening runs
- **THEN** the image is recorded `inconclusive`, reason `uske/report-missing`, and no verdict is
  signed on it

#### Scenario: The kept report was altered

- **GIVEN** a placed image to replay, or whose verdict is still to sign, and a kept report whose
  sha256 is not its name
- **WHEN** the next screening runs
- **THEN** the image is recorded `inconclusive` once, reason `uske/report-altered`, and no verdict is
  signed on it
- **AND** the next renewal analyzes it, whatever the age of its findings

#### Scenario: A rule reads an analyzer the report does not have

- **GIVEN** a placed image, and a playbook whose new critical rule stays incomplete on its report
- **WHEN** the next screening runs
- **THEN** the image is recorded `inconclusive` and no verdict is signed, if no critical rule failed
- **AND** a `FAILED` verdict is signed if another critical rule failed

### Requirement: A verdict is renewed before its readers refuse it for its age

A renewal SHALL have analyzed again, by its placed digest, every placed image whose last conclusive
analysis is older than an age the operator sets, or whose last replay was inconclusive, in the order
of their last attempt and up to a limit per run that the operator sets for all the policies
together. It SHALL record one decision per analysis, on the placed digest, with the digest of its
source, and have the placer sign the conclusive ones: `PASSED` for `direct-placement`, `FAILED`
otherwise. An analysis that does not conclude MUST be recorded, MUST NOT sign a new verdict, and
SHALL be tried again at a later run. An image a person decided on MUST be left alone.

#### Scenario: A verdict past the age

- **GIVEN** a placed image whose analysis is older than the renewal age, and still passes
- **WHEN** a renewal runs
- **THEN** the judge analyzes the placed digest, and a `PASSED` verdict is signed on it, with the
  date of the new analysis

#### Scenario: A renewed image that now fails

- **GIVEN** a placed image past the renewal age, that the playbook now refuses
- **WHEN** a renewal runs
- **THEN** the journal gains its decision, marked `standing`, and a `FAILED` verdict is signed

#### Scenario: The analysis does not complete

- **GIVEN** a placed image past the renewal age, and a judge that fails on it
- **WHEN** a renewal runs
- **THEN** the image is recorded `inconclusive`, no new verdict is signed, and the next run has it
  analyzed again

#### Scenario: More images than the limit

- **GIVEN** three images past the renewal age, in two policies, and a limit of two
- **WHEN** two renewals run
- **THEN** the first analyzes two images, and the second the third
