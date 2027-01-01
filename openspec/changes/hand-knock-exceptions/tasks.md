## 1. The line (independent of knock)

- [x] 1.1 `uske import` refuses an exception without a person or a rationale.
- [x] 1.2 The GitHub issue suggests `arbitration.reason`.
- [x] 1.3 The operations guide shows the line.

## 2. The hand-over (after SNCFdevelopers/knock#421)

- [x] 2.1 Refresh the copy of knock's plan schema; add the field to `gate.PlannedOperation`.
- [x] 2.2 `gate._decide`: `exception`, `exception-incomplete`, `exception-staged`; `approve` marks
  the operation.
- [x] 2.3 `approve_plan`: an exception skips `attach_evidence`; its count is reported apart.
- [x] 2.4 `decisions`: a placement line is never marked `no arbitration`.
- [x] 2.5 Move the knock image to the release that carries the field.

## 3. Documentation

- [x] 3.1 Operations guide: the path from the line to the placed image.
- [x] 3.2 How-it-works. No ADR: knock's ADR 0074 (place an image by exception) records the decision.

## 4. Proof

- [x] 4.1 `uske screen` on the fakes: the line places the image, records the digest, and a second
  screening places nothing; a new digest is judged; `abandoned` and `rejected` are withheld.
- [x] 4.2 `uske screen` with the real `knock`, regctl and cosign on a local registry: a refused image,
  a merged line, `knock verify` on the placed image.
- [ ] 4.3 The same on the bench, in the workflow.
