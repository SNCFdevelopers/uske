## 1. The line (independent of knock)

- [x] 1.1 `uske import` refuses an exception without a person or a rationale.
- [x] 1.2 The GitHub issue suggests `arbitration.reason`.
- [x] 1.3 The operations guide shows the line.

## 2. The hand-over (after SNCFdevelopers/knock#421)

- [ ] 2.1 Refresh the copy of knock's plan schema; add the field to `gate.PlannedOperation`.
- [ ] 2.2 `gate._decide`: `exception`, `exception-incomplete`, `exception-staged`; `approve` marks
  the operation.
- [ ] 2.3 `approve_plan`: an exception skips `attach_evidence`; its count is reported apart.
- [ ] 2.4 `decisions`: a placement line is never marked `no arbitration`.
- [ ] 2.5 Move the knock image to the release that carries the field.

## 3. Documentation

- [ ] 3.1 Operations guide: the path from the line to the placed image.
- [ ] 3.2 ADR, how-it-works, glossary.

## 4. Proof

- [ ] 4.1 `uske screen` on the fakes: the line places the image, records the digest, and a second
  screening places nothing; a new digest is judged; `abandoned` and `rejected` are withheld.
- [ ] 4.2 The bench: a refused image, a merged line, `knock verify` on the placed image.
