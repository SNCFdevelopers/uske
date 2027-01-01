---
summary: >-
  A placed-by-exception line merged in the policies repository makes the next screening hand the operation to knock as an exception, and the placement is recorded.
---

# Proposal: hand knock an exception recorded in the journal

Issue #178, under initiative #174 (a decision stays true after admission). Blocked by
SNCFdevelopers/knock#421, which lets knock place an image by exception.

## Why

`placed-by-exception` is a state a person writes. Nothing acts on it: the screening withholds the
image as refused, and someone has to place it by hand, outside the gate and outside the journal.

## What Changes

- The approved plan carries the operation of an excepted digest, marked as an exception, with the
  person, the rationale and the date. The merge of the line is the approval.
- The placed digest is recorded, like any placement.
- `uske import` refuses an exception without a person or a rationale, and says what is missing.
- The GitHub issue suggests a line the import accepts: it wrote `why` where the journal says
  `reason`.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `rebuild-gate`: an excepted source is handed back, marked.
- `journal-storage`: what a hand-written exception must carry.

## Impact

`uske/gate.py`, `uske/cli.py`, `uske/decisions.py`, `uske/outcomes.py`, `uske/github_issues.py`,
the copy of knock's plan schema, the operations guide. No new dependency, no workflow step.
