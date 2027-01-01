# Cross-cutting Concepts

> LEAN level: only the concepts that touch at least two blocks.

## Fail closed

Anything that is not a readable answer places nothing, as a refusal does, without being one.
*Outcomes* returns `inconclusive` for
a report that is missing, empty, unreadable or has no conclusion; the *Gate* returns nothing for an
inconclusive digest; a missing apply file means that nothing was applied; a policy with an unknown
track is never sent to the judge. The *Census* does the opposite, and says so: an image whose usage
stays unanswered is counted separately, so that the figure it publishes does not drop silently. So
is a stamped image whose journal cannot say whether `uske` placed it.

## A journal that only moves forward

The *Journal* appends, never rewrites, and refuses a line older than the last one for the same
digest. The *Gate* and `pending` read the latest states of this journal to decide what is still
due. That is what makes a replay safe (R-4), and a decision contestable (R-5). Correcting a wrong
line means appending a new one, dated now — a line appended by hand (a reopening, a placement by exception, an abandonment) is the only
written use of this.

## Business outcome, technical failure

All the *Subcommands* follow the same rule: a business outcome — rejected, remediation
required, inconclusive — exits with code 0; only a technical failure exits with code 1, and that is what
Argo replays. A business outcome is therefore never replayed by mistake, and a technical failure is
never taken for a refusal.

## Files between the steps

No block keeps state in memory from one step to the next. The *Child Workflow* passes files on
`/work`, an artifact that each step receives and hands back — no volume is shared —, in formats that the other tools write (`knock`'s plan and audit, `regis`'s report) or that `uske`
writes as JSON. Each step can be reread, replayed and tested with its input files alone.

## What is not in the code

The policies, their owners and their tracks are in the policy repository; the addresses and the
secrets, in the environment. `uske` carries no business knowledge: a track names its playbook
file (`playbooks.py`), and what the playbook decides is read from it: its accepting
tiers, the `id` of the others and its `curable` rules.

## Security

- **Secrets** arrive through the environment, from Kubernetes `Secret`s, and are never workflow
  parameters: they do not show in the Argo interface.
- **Least privilege**: the service account can only report step outputs and artifact GC tasks,
  and create and watch the child Workflows (*Deployment View*). The journal's S3 keys reach only
  the steps that read or write it.
- **Two signing keys**: the placer admits with one and signs re-judgments with another. `uske` never
  falls back from the second to the first: without it, no re-judgment is signed.
- **Nothing is taken on trust**: the *Tracker sync* verifies the placer's CycloneDX attestation,
  with its public key, before sending an inventory. One exception, never in the deployed workflow:
  `--unverified-registry` sends the unsigned inventories of one named host, tagged
  `sbom:unverified`.
- **What `uske` does not protect**: the transit, which the registry must close to consumers
  (RISK-04), and the journal against whoever administers its bucket (RISK-01).
