# repository-method Specification

## Purpose
The state the repository holds since it entered the method: a discovery with ordered quality
goals, inherited ADRs that each carry a verifiable verdict and the provenance of their values,
and an architecture document that the architecture ADR names.

## Requirements

### Requirement: The discovery declares ordered quality goals

The repository MUST hold an `openspec/discovery.md` file whose `## Quality goals` section
lists three to five goals, numbered in the order in which they win in a conflict.
Each goal MUST say what it makes us give up. The section MUST NOT name a technology.

#### Scenario: Two goals contradict each other

- **GIVEN** a change for which two quality goals call for opposite choices
- **WHEN** a person or an agent reads `openspec/discovery.md`
- **THEN** the rank of the goals names the one that wins, with no other source to consult

#### Scenario: A goal costs nothing

- **GIVEN** a quality goal written without a trade-off
- **WHEN** the discovery is reviewed
- **THEN** the goal is refused until it says what it gives up

### Requirement: No verdict without an answer received

An inherited ADR MUST NOT move from `proposed` to `accepted` or `rejected` until a person has
answered, including when each of its values is proved by a file in the repository. An
inference (the history, silence, the state of the repository) MUST NOT stand in for an answer.

#### Scenario: An ADR entirely proved by the repository

- **GIVEN** a `proposed` inherited ADR whose values can all be read in files of the repository
- **WHEN** the verdicts are conducted
- **THEN** the evidence is shown and a confirmation is asked for
- **AND** the status changes only after that confirmation

#### Scenario: A question stays unanswered

- **GIVEN** a `proposed` inherited ADR for which no answer was received
- **WHEN** the verdicts are conducted
- **THEN** the ADR stays `proposed`, and its file is not changed
- **AND** it appears in the final table marked *unanswered*

### Requirement: Each ruled value carries its provenance

An inherited ADR that receives the `accepted` verdict MUST write each value in the `traits:` block
of its frontmatter, and MUST say in its body where each one comes from: *observed*, with the
file that sets it, or *answered*, with the date of the answer. It MUST fill in `date:` and
`authors:`, write its consequences, and no longer contain the instructions for the verdict.

#### Scenario: Finding where a value comes from

- **GIVEN** an `accepted` inherited ADR
- **WHEN** a person disputes a value of its `traits:` block weeks later
- **THEN** the body of the ADR says whether the value was observed, and in which file, or answered, and on which date

#### Scenario: A value written only in prose

- **GIVEN** an inherited ADR whose decision is in the body but one of whose `traits:` keys is empty
- **WHEN** the check of the `docs/adr/` directory runs
- **THEN** it names that file and the empty key

### Requirement: A rejected verdict says what stands in its place

An inherited ADR that receives the `rejected` verdict MUST remove its whole `traits:` block and MUST
write in its body what stands in for the decision in this repository.

#### Scenario: The question does not arise in this repository

- **GIVEN** an inherited ADR whose question does not apply to the repository
- **WHEN** it receives the `rejected` verdict
- **THEN** its frontmatter no longer contains any `traits:` key
- **AND** its body says what an agent must follow instead
- **AND** the check of the `docs/adr/` directory passes for that file

### Requirement: Verdicts are checked mechanically

The check of the `docs/adr/` directory against its schema MUST pass for every ADR that carries
a verdict. The only files it names MUST be those that appear in the final table marked
*unanswered*.

#### Scenario: All ADRs received an answer

- **GIVEN** ten inherited ADRs that each received a verdict
- **WHEN** the check of the `docs/adr/` directory runs
- **THEN** it names no file

#### Scenario: An ADR stayed unanswered

- **GIVEN** an inherited ADR that stayed `proposed` for lack of an answer
- **WHEN** the check of the `docs/adr/` directory runs
- **THEN** it names that file, and that file only
- **AND** that file appears in the final table marked *unanswered*

### Requirement: A final table reports the verdicts

Conducting the verdicts MUST end with a four-column table (the ADR as a link, its
topic, the decisions taken, its status) that lists every inherited ADR, ruled or not.

#### Scenario: Reading the state of the decisions at a glance

- **GIVEN** the verdicts conducted
- **WHEN** a person reads the final table
- **THEN** they find every inherited ADR in it, with its status and its values, or the mark *unanswered*

### Requirement: The architecture ADR names the architecture document

The repository MUST hold an architecture document at `docs/architecture/arc42.md`, and the
`architecture.document` trait of the inherited architecture ADR MUST name it. The document MUST
contain an introduction whose quality goals are those of `openspec/discovery.md`, in the
same order, and a decisions section that links to each ADR carrying a verdict.
It MUST NOT present as decided a technology that no ruled ADR decides.

#### Scenario: The goals of the document and of the discovery diverge

- **GIVEN** an architecture document whose quality goals differ from those of the discovery, in content or order
- **WHEN** the document is reviewed
- **THEN** the gap is raised as a critical finding and fixed before the change ends

#### Scenario: An ADR that stayed unanswered

- **GIVEN** an inherited ADR that stayed `proposed`
- **WHEN** the decisions section is written
- **THEN** it does not present it as a decision taken
