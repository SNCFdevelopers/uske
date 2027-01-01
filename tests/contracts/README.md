# Contracts

Copies of the schemas knock and regis publish for the documents uske reads.
`tests/test_contracts.py` checks every field of uske's models against them: a field uske reads
must be one the publisher writes, with a type it can hold.

| Copy | Published at | uske's model |
| --- | --- | --- |
| `knock/reconcile-plan.schema.json` | knock `docs/reference/schemas/` | `gate.ReconcilePlan` |
| `knock/applied-operations.schema.json` | knock `docs/reference/schemas/` | `gate.AppliedOperations` |
| `knock/staged-rebuilds.schema.json` | knock `docs/reference/schemas/` | `gate.StagedRebuilds` |
| `knock/signed-verdicts.schema.json` | knock `docs/reference/schemas/` | `standing.SignedVerdicts` |
| `knock/rejudgments.schema.json` | knock `docs/reference/schemas/` | none: `standing.rejudgments` writes it |
| `knock/coverage-report.schema.json` | knock `docs/reference/schemas/` | `dtsync.CoverageReport` |
| `knock/mirror-policy.schema.json` | knock `docs/reference/schemas/` | `policies.MirrorPolicy` |
| `knock/usage-oracle-answer.schema.json` | knock `docs/reference/schemas/` | `census.OracleAnswer` |
| `regis/report/report.schema.json`, `regis/playbook/result.schema.json` | regis `regis/schemas/` | `outcomes.Report` |
| `regis/playbook/v1alpha1/playbook.schema.json` | regis `regis/schemas/` | `playbooks.Playbook` |

`mise run contracts` also refreshes `deploy/kind/kyverno/require-fresh-knock-verdict.yaml`, the
Kyverno policy knock publishes: run `mise run bench:kyverno` after it.

Refresh with `mise run contracts`, then run the tests. A failure means a publisher changed
what uske reads: change the model in the same pull request as the refreshed copy.
