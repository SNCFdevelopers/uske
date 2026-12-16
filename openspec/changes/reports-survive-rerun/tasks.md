## 1. Workflow

- [x] 1.1 The hook commits `reports/<name>/` with `<name>.jsonl`, with `-f`; test: the cited
      report is in the commit of its line, and only this policy's reports leave.
- [x] 1.2 The branch is created by an empty commit; test: a new branch holds no file.
- [x] 1.3 A branch that ignores `reports/` gets them anyway; test with a `v0.11.0` `.gitignore`.
- [x] 1.4 The artifact takes only the reports written after the clone; test against a branch that
      already holds a report.

## 2. Documentation

- [x] 2.1 Guide: where to read a report on the branch; re-running a failed job is safe.
- [x] 2.2 Reference: products and journal commits.
- [x] 2.3 arc42: section 7, ADR 0030 in section 9, RISK-13 closed in section 11.

## 3. Proof

- [x] 3.1 Bench: a job that judged is re-run, and the cited report stays on the branch (run
      39028551786).
- [ ] 3.2 Pull request green, then archive `screen-workflow-followups` and this change.
