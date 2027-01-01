# Quality Requirements

> LEAN level: at least one scenario per goal of *Quality Goals*, with the measure that says whether
> it is met. The `QS-nn` identifiers are stable: an abandoned scenario is marked *Retired* and keeps
> its number.

## Quality Requirements Overview

| Goal | Scenarios |
|------|-----------|
| 1. Safety `#safe` | QS-01, QS-02 |
| 2. Contestability `#secure` | QS-03, QS-04 |
| 3. Operability `#operable` | QS-05, QS-06 |
| 4. Thinness `#flexible` | QS-07 |

## Quality Scenarios

| ID | Stimulus | Environment | Expected response | Measure | Met? |
|----|----------|-------------|-------------------|---------|------|
| QS-01 | The judge fails, or returns a report that is empty, unreadable or has no known tier | degraded | The outcome is `inconclusive`; no operation is returned to the placer for this digest | **0** operations returned, across the six cases of the test | yes — `test_fail_closed` |
| QS-02 | A remediated image is refused at the second gate | normal | The source is closed and is no longer remediated | **0** remediation orders for this source in the following screenings, under the same playbook | yes — `test_a_refused_rebuild_closes_its_source` |
| QS-03 | A team contests a refusal that is three weeks old | normal | Date, state, playbook and reason found with `uske decisions` | **1 minute** at most, from question to answer | **not measured** — no real journal is three weeks old (RISK-02) |
| QS-04 | Two successive copies of a journal file are compared | normal | The older one is a prefix of the newer one | **0** modified or deleted lines | partly — `test_append_only_and_repeat_suppressed` covers `uske`; in the cluster, the bucket's version history shows an overwrite or a deletion, but a bucket administrator can delete versions (RISK-01) |
| QS-05 | A first gate is replayed after a source was closed | degraded | The source stays closed | **0** lines that reopen it | yes — `test_replaying_the_first_gate_does_not_reopen_a_closed_source` |
| QS-06 | The placer fails while applying the approved plan | degraded | What was placed is recorded; the rest is approved again at the next screening, without judging it again | **0** lines lost, **0** calls to the judge for an operation already approved; **one** person restarts | yes — `test_failed_placement_is_approved_again_without_regis` |
| QS-07 | The judge or the placer is removed from the repository | normal | `uske` has nothing left to decide | **0** judging rules in `uske/`; the only business table is `playbooks.py` | yes, by review — no test checks it |
