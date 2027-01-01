## ADDED Requirements

### Requirement: An exception in the journal is handed to the placer

When the last decision on a source digest is `placed-by-exception`, the screening SHALL hand its
operation back to the placer, marked as an exception with the person, the rationale and the date the
author wrote. It MUST NOT require a judged report, nor judge that digest again. The placed digest
SHALL be recorded on the source. An exception without a person or a rationale MUST be withheld. So
MUST an operation the plan declares `staged`: the image built has a digest nobody decided on.

#### Scenario: A merged exception

- **GIVEN** a `rejected` source, then an imported `placed-by-exception` line on its digest
- **WHEN** the next screening runs
- **THEN** the approved plan carries the operation, marked as an exception
- **AND** the journal records the digest the placer wrote

#### Scenario: The tag moves upstream

- **GIVEN** an exception on digest A, and a plan whose operation is now on digest B
- **WHEN** the screening runs
- **THEN** B is judged, and the exception on A does not place it

#### Scenario: An exception abandoned later

- **GIVEN** an exception on a digest, then an `abandoned` line on it
- **WHEN** the plan is filtered
- **THEN** the operation is withheld
