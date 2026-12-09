# Context and Scope

> LEAN level: one diagram and one table per context. The boundary fits in one sentence — `uske`
> and its journal are inside, everything it works with is outside. The structure diagrams of this document
> (sections 3, 5 and 7) are views of the LikeC4 model in [`../model/`](../model/), written
> into the page as Mermaid, which GitHub renders, by `make views`; edit the model, never the
> generated block. Sequences and flows are drawn in Mermaid by hand (sections 6 and 8).
> The `IF-nn` identifiers are those of this document: an `IF-nn` cited in the code comes from the
> reference dossier, and does not designate the same interface.

## Business Context

`uske` is **in the middle and holds nothing**: each partner below judges, places, counts or
tracks, and `uske` only passes them what another one produced. The only thing it owns is the
**results journal** — that is why the journal is inside, and not a partner.

<!-- likec4:context -->
```mermaid
---
title: "Business context"
---
graph TB
  Scheduler@{ shape: rectangle, label: "Scheduler" }
  Repository@{ shape: disk, label: "Policy and playbook repository" }
  Registry@{ shape: disk, label: "Registry" }
  Owner@{ shape: rectangle, label: "Platform owner" }
  Reader@{ shape: rectangle, label: "Application team, auditor" }
  Uske@{ shape: rectangle, label: "uske" }
  Knock@{ shape: rectangle, label: "Placer (knock)" }
  Regis@{ shape: rectangle, label: "Judge (regis)" }
  Tracker@{ shape: rectangle, label: "Vulnerability tracker" }
  Oracle@{ shape: rectangle, label: "Usage oracle" }
  Scheduler -. "`IF-01 trigger / outcome`" .-> Uske
  Repository -. "`IF-02 policies, playbooks`" .-> Uske
  Uske -. "`IF-03 plan / plan minus withheld`" .-> Knock
  Uske -. "`IF-04 digest, playbook / verdict`" .-> Regis
  Registry -. "`IF-05 what is in it`" .-> Uske
  Uske -. "`IF-06 signed inventories, removals`" .-> Tracker
  Uske -. "`IF-09 suspects / last use`" .-> Oracle
  Owner -. "`IF-07 replay, reopening / timeline`" .-> Uske
  Reader -. "`IF-08 an image / its decisions`" .-> Uske
  classDef primary fill:#3b82f6,stroke:#2563eb,color:#eff6ff
  class Scheduler,Repository,Registry,Owner,Reader,Uske,Knock,Regis,Tracker,Oracle primary
  linkStyle 0,1,2,3,4,5,6,7,8 stroke:#8D8D8D,stroke-dasharray:8 4
```
<!-- /likec4:context -->

| ID | Partner | What comes into `uske` | What goes out of `uske` |
|----|---------|------------------------|-------------------------|
| IF-01 | **Scheduler** | The trigger of a screening | An outcome: success (refusals and inconclusive results included) or technical failure, to replay |
| IF-02 | **Policy and playbook repository** | The active policies and their track; the playbooks; the journal lines written by hand, next to each policy (`<policy>.journal.jsonl`) | nothing — read, never written |
| IF-03 | **Placer** (`knock`) | Its plan; what it held in transit; what it placed | The plan minus the withheld operations (refused or inconclusive); the list to promote |
| IF-04 | **Judge** (`regis`) | A verdict and its report, per digest | A digest and the playbook that the track calls for |
| IF-05 | **Registry** | What is in it | nothing — read, never written; `uske` neither places anything in it nor removes anything from it |
| IF-06 | **Vulnerability tracker** | What it already tracks | The inventories signed by the placer; the removal of what has left the registry |
| IF-07 | **Platform owner** | The replay of a screening; a reopening line, through the policy repository | The timeline of an image's decisions |
| IF-08 | **Application team, auditor** | An image, or a state and a period | The decisions, the playbook and the reason for each one — read-only |
| IF-09 | **Usage oracle** — the command that the in-house retention already runs | The last time an image was used, or nothing | Only the images suspected of bypass, one by one |

**Outside the boundary, even if you think they are inside:**

- **The transit**, a repository path on the registry (see *Glossary*). `uske` names it to the
  placer, but neither reads nor writes it: the placer
  holds images there, the judge reads them there. Closing it to consumers is the registry's job.
- **Signing and attestation**: the placer signs; `uske` verifies a signature before sending an
  inventory (IF-06), and produces none.
- **The judging rules**: they live in the playbooks (IF-02) and in the judge. The only table that
  `uske` keeps is the one that maps a track to a playbook.

The rest of what is out of scope — generic glue, graphical interface — is set in the *Business
Context* of the first section.

## Technical Context

Each business interface has a single channel. **In the cluster, no `uske` subcommand starts
`regis` or `knock` as a process**: the workflow that `uske` ships (`deploy/base`) runs each one in
its own image, at its own step of the child Workflow, and the steps pass files to each other on
`/work`, which travels from step to step as an Argo artifact (*Cross-cutting Concepts*, *Files
between the steps*). When this document says that `uske` calls the judge or the placer, it means
this: its workflow runs the tool, and a following subcommand reads what it left. **Outside the
cluster, `uske screen` runs them itself**, by the same command lines, and reads the same files and
exit codes (`SDR-0024`). `uske` speaks HTTP only to the two APIs it knows by name.

| ID | Channel | Format | Authentication |
|----|---------|--------|----------------|
| IF-01 | Argo Workflows: a `CronWorkflow` chains the `uske` subcommands ([`deploy/base`](../../../deploy/base)) | Command-line arguments, JSON on standard output; exit code 0 (business outcome) or 1 (technical failure, which Argo replays) | The `CronWorkflow` service account |
| IF-02 | `git`: the repository is checked out at each screening, in the `checkout` step | YAML (policies, playbooks); JSON Lines (the hand-written lines, which the `import` step pours into the journal) | The repository's own; named by the overlay's `repository` parameter |
| IF-03 | Separate Argo steps, `knock` image: `reconcile --plan-out`, `--apply-plan`, `--stage-to`, `promote`; files on `/work` | JSON (plan, audit) | `knock`'s registry credentials (`KNOCK_REGISTRIES`) |
| IF-04 | Separate Argo step, `regis` image: `regis analyze`; its exit code is passed to `uske classify` (`--regis-exit`) | JSON (report), on `/work` | `regis`'s registry credentials, on the destination host |
| IF-05 | HTTP, Harbor API `/api/v2.0` (`uske census`) | JSON | Basic: `HARBOR_URL`, `HARBOR_USER`, `HARBOR_PASSWORD` |
| IF-06 | HTTP, Dependency-Track API `/api` (`uske dt-plan`, `dt-publish`, `dt-retire`) | JSON; CycloneDX inventories | API key: `DT_URL`, `DT_API_KEY` |
| IF-07 | A merge request on the policy repository, for a hand-written line; `uske decisions` in a throwaway pod or on a workstation, with the journal's S3 credentials (`docs/how-to/operate.md`, *Why was an image not placed?*) | A JSON line in `<policy>.journal.jsonl`; Markdown output from `uske decisions` | The repository's review for a line; for a read, the Secret `uske-journal` and the person's Kubernetes permissions on the namespace |
| IF-08 | The same `uske decisions` command | Markdown (Mermaid timeline and table) | Same, read only |
| IF-09 | Child process of `uske census`: the command named by `KNOCK_USAGE_ORACLE_CMD` | JSON on standard input; `{"last_seen": …}` on output, exit code 0 to answer | The command's own |
