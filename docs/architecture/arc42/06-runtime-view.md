# Runtime View

> LEAN level: seven scenarios in numbered prose; the two gates, R-1 and R-2, also have their
> sequence diagram. Names in italics are the blocks of *Building Block View*; the `IF-nn` are the
> interfaces of *Context and Scope*. Each step named in `code` is a step of
> [`deploy/base/workflowtemplate.yaml`](../../../deploy/base/workflowtemplate.yaml).

## R-1 — A screening, a copy placed

The nominal case: a sound image, copied as is. The diagram also shows the branch of R-3.

```mermaid
sequenceDiagram
  autonumber
  participant W as Workflow
  participant K as knock
  participant R as regis
  participant S as Subcommands
  participant J as Journal
  W->>S: list
  loop each policy, one at a time
    W->>K: reconcile --plan-out
    K-->>W: plan, on /work
    W->>S: pending, resolve
    S->>J: what is already decided
    loop each digest still due
      W->>R: regis analyze
      R-->>W: report and exit code
      W->>S: classify (Outcomes)
      alt readable report
        S-->>W: the verdict's outcome
      else judge failed, unreadable report (R-3)
        S-->>W: inconclusive
      end
    end
    W->>S: record
    S->>J: appends the lines
    W->>S: approve (Gate)
    S-->>W: plan minus withheld
    W->>K: reconcile --apply-plan
    K-->>W: what was placed
    W->>S: record-applied
    S->>J: link from source to placed
  end
```


1. The scheduler starts a screening (IF-01); the *Parent Workflow* checks out the policy
   repository (`checkout`, IF-02), `import` pours the hand-written lines into the *Journal*, then
   `list` extracts the active policies from the repository.
2. For each policy, a *Child Workflow* (one lock per policy): `prepare`,
   then the placer writes its plan without placing anything (`plan`, IF-03).
3. `pending` removes from the plan what the *Journal* has already decided under the track's current
   playbook, or by hand; `resolve` asks the
   *Policies* for the playbook that the track calls for.
4. For each digest still due, the judge analyses it (`regis`, IF-04); *Outcomes* reduces its report
   to an outcome, and `classify` writes the line for it on `/work`.
5. `record` appends these lines to the *Journal*, one new segment, unless a line another run
   wrote since the screening started wins on the same digest: then the step fails, and nothing is
   placed. `approve` asks the *Gate* for the plan minus the withheld operations, refused or
   inconclusive, then the placer applies only that (`place`, IF-03).
6. `record-applied` records what was placed. The screening ends in success.

## R-2 — A source to remediate, and the second gate

```mermaid
sequenceDiagram
  autonumber
  participant W as Workflow
  participant K as knock
  participant R as regis
  participant S as Subcommands
  participant J as Journal
  W->>S: approve (Gate)
  S-->>W: approved plan, with a remediation order
  W->>K: reconcile --apply-plan --stage-to transit
  K-->>W: images held in transit
  loop each held image
    W->>R: regis analyze, by its digest
    R-->>W: report
    W->>S: classify (Outcomes)
  end
  W->>S: record, then approve
  S->>J: second gate lines
  alt direct placement
    S-->>W: list to promote
    W->>K: promote
    W->>S: record-promoted
  else refused
    S->>J: rejected, uske/remediation-refused: the source is closed
  end
```


1. As in R-1 up to step 4; the outcome is *remediation required*, and each failed critical rule
   is tagged `curable` in the track's playbook.
2. The *Gate* returns the operation with a remediation order, only if the workflow names a
   transit; without a transit, the source is recorded as `inconclusive` (`uske/no-transit`) and
   judged again at the next screening. Copies and rebuilds by simple transformation are placed
   directly, without a second gate.
3. The placer remediates and holds the image in transit (`place-staged`), without placing it.
4. `second-gate`: the judge analyses the held image **by its own digest**. Only a *direct
   placement* outcome is returned to the placer for promotion.
5. A refused remediation closes its source: a `rejected` line, reason
   `uske/remediation-refused` (older lines say `uske/rebuild-refused`), and the source is no longer
   remediated until its playbook changes or a person reopens it. An order on an import that declares no `remediate:` also closes it
   (`uske/remediation-undeclared`). An image held without a verdict is retried, three times at
   most.

## R-3 — The judge does not answer

The scenario that demonstrates the **Safety** goal.

1. `regis` fails, or its report is empty, unreadable, or has no conclusion. The step fails without
   stopping the screening (`continueOn: failed`).
2. `classify` receives its exit code (`--regis-exit`); *Outcomes* returns `inconclusive`.
3. The *Gate* returns **no** operation for this digest: nothing is placed.
4. The screening ends in success — an inconclusive result is a business outcome, exit code 0 — and
   the next one judges the digest again, since the *Journal* does not consider it decided.

## R-4 — A step fails, and you replay

The scenario that demonstrates the **Operability** goal.

1. A step fails technically (exit code 1: unreadable policy, unreachable registry). Argo retries
   it twice, after 10 and then 20 seconds; only the step is replayed, never the whole policy.
2. If it fails again, the screening fails. The platform owner starts it again as is.
3. The replay places nothing twice: `pending` keeps only what is still due, and `record` does not
   write a line older than the last one for the same digest — a closed source stays closed.
4. If the placer's apply fails, what was placed is recorded first (`continueOn`), then
   `place-failed` makes the screening fail: the failure stays visible, and nothing that was placed
   is lost. An operation that was approved but not placed is approved again at the next screening,
   without judging it again.

## R-5 — Finding why an image did not arrive

The scenario that demonstrates the **Contestability** goal.

1. A team or an auditor asks for the decision on an image (IF-08).
2. The platform owner runs `uske decisions` with the journal's S3 credentials, in a throwaway pod
   or on a workstation (`docs/how-to/operate.md`, *Why was an image not placed?*).
3. The *Journal* reads back all the lines for the image, in file order, and returns a timeline and
   a table: date, state, playbook, reason, screening, report.
4. A short reference gets the full references as suggestions. A decision is there as soon as its
   `record` step has ended, before the placement it allows.

## R-6 — A playbook changes, and images are already placed

The scenario that keeps a decision true after admission.

1. At the end of each policy, `replay-plan` asks the *Journal* for the placed images last decided
   under another playbook. With none, and no verdict due, the scenario stops there: one pod.
2. `replay` runs the judge's `evaluate` on each report kept: no registry, no new analysis.
3. `replay-record` writes one decision per image, marked `standing`. A missing report gives
   `inconclusive` (`uske/report-missing`), and so does an altered one (`uske/report-altered`), or one
   a verdict to sign rests on. A replay that failed gives no line, and is tried again.
4. `verdicts` lists the signatures due: the last conclusive judgment rests on another report than
   the last verdict signed. The placer signs them (`knock sign-verdicts`, IF-03) `PASSED` or
   `FAILED`, on the placed digest, with a key that cannot admit. Without that key, none is signed.
5. `record --signed` writes each signed verdict. What the placer could not sign stays due, and the
   policy fails once the others are recorded.

## R-7 — A verdict nears the age its readers refuse

The renewal runs on its own schedule, in [`deploy/base/renewal.yaml`](../../../deploy/base/renewal.yaml).

1. `renew-plan` reads every *Journal* and chooses the placed images with the oldest analysis, and
   those a replay could not conclude on, up to one limit for the fleet. With none, the scenario
   stops there.
2. Each policy concerned gets one child Workflow. `renew-pending` names its images by their placed
   digest, and the judge analyzes them as in R-1. No lock is held: screenings go on.
3. The child takes the policy's lock, then `record` writes one decision per image, marked
   `standing`, with its `source`. A line written since the pass started wins (R-4).
4. `verdicts` and the placer sign as in R-6. An image whose analysis did not conclude is asked about with the
   verdict it already has: the placer says whether it left the registry.
