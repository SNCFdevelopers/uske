# Building Block View

> LEAN level: level 1 only, as a diagram and a table. A block is a group of `uske/` modules, or
> the `deploy/base` workflow; none goes down to file level more than needed — the package has
> twelve flat modules, and most blocks have only one.

## Whitebox Overall System

**Two blocks at the centre, without input/output, and adapters around them.** *Outcomes* and
*Gate* decide; everything else reads, writes or talks to a partner. This is the shape that
[`SDR-0003`](../../adr/SDR-0003-architecture.md) aims for, half reached: both are already pure, but
nothing in the directory tree separates the domain from the adapters (`DEBT-01`).

<!-- likec4:blocks -->
```mermaid
---
title: "Whitebox overall system"
---
graph TB
  UskeParent@{ shape: rectangle, label: "Parent Workflow (uske-screening)" }
  UskeScreen@{ shape: rectangle, label: "Screen (screen.py)" }
  UskeChild@{ shape: rectangle, label: "Child Workflow (uske-policy)" }
  UskeCli@{ shape: rectangle, label: "Subcommands (cli.py)" }
  UskeGate@{ shape: rectangle, label: "Gate (gate.py)" }
  UskeCensus@{ shape: rectangle, label: "Census (census.py)" }
  UskeDtsync@{ shape: rectangle, label: "Tracker sync (dtsync.py)" }
  UskeJournal@{ shape: rectangle, label: "Journal (results.py, journal.py, decisions.py)" }
  UskePolicies@{ shape: rectangle, label: "Policies (policies.py, playbooks.py)" }
  UskeOutcomes@{ shape: rectangle, label: "Outcomes (outcomes.py)" }
  UskeParent -. "`one per policy`" .-> UskeChild
  UskeParent -. "`command line`" .-> UskeCli
  UskeChild -. "`command line`" .-> UskeCli
  UskeScreen -.-> UskeCli
  UskeScreen -.-> UskeGate
  UskeScreen -.-> UskePolicies
  UskeScreen -.-> UskeJournal
  UskeCli -. "`deferred import`" .-> UskeScreen
  UskeCli -.-> UskeGate
  UskeCli -.-> UskeOutcomes
  UskeCli -.-> UskePolicies
  UskeCli -.-> UskeJournal
  UskeCli -.-> UskeCensus
  UskeCli -.-> UskeDtsync
  UskeGate -.-> UskeOutcomes
  UskeGate -.-> UskePolicies
  UskeGate -.-> UskeJournal
  UskeJournal -.-> UskeOutcomes
  UskeDtsync -.-> UskePolicies
  classDef primary fill:#3b82f6,stroke:#2563eb,color:#eff6ff
  class UskeParent,UskeScreen,UskeChild,UskeCli,UskeCensus,UskeDtsync,UskeJournal,UskePolicies primary
  classDef green fill:#428a4f,stroke:#2d5d39,color:#f8fafc
  class UskeGate,UskeOutcomes green
  linkStyle 0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18 stroke:#8D8D8D,stroke-dasharray:8 4
```
<!-- /likec4:blocks -->

Green: without input/output. Each arrow is an import dependency, except the three that
leave the Workflows.

| Block | Responsibility | Source | Depends on | Interfaces | Input/output |
|-------|----------------|--------|------------|------------|--------------|
| **Parent Workflow** | Fix what a screening shares — the repository commit, the epoch, the `run` —, import the hand-written lines into the journals, list the policies, create one child Workflow per policy and wait for it, then name the failed policies | `deploy/base/workflowtemplate.yaml`, `uske-screening` | Child Workflow; the `import` and `list` subcommands, through their command line | IF-01, IF-02 | yes |
| **Child Workflow** | Chain the steps of one policy: run `knock`, `regis` and the `uske` subcommands, each in its own image, and pass them its work as artifacts; write its policy's journal under the S3 prefix before each placement | `deploy/base/workflowtemplate.yaml`, `uske-policy` | the subcommands, through their command line | IF-01, IF-02, IF-03, IF-04 | yes — that is its purpose |
| **Screen** | Run a whole screening outside the cluster, in the child's order: start `regis` and `knock` by their command line, read their files and exit codes, write the journal before each placement, run the `USKE_AFTER_RECORD` hook | `uske/screen.py` | Subcommands (their decision functions), Gate, Policies, Journal | IF-03, IF-04 | yes |
| **Subcommands** | One subcommand per step: read the files and the environment, call the block that decides, write JSON, and turn the outcome into an exit code (0 business, 1 technical) | `uske/cli.py` | all the blocks below; Screen, for the `screen` verb only | IF-01, IF-07, IF-08 | yes |
| **Outcomes** | Reduce a judge report to one of the four outcomes, failing closed | `uske/outcomes.py` | — | IF-04, through the report that the subcommands pass to it | **no** |
| **Gate** | Return the plan minus the withheld operations, refused or inconclusive; count the attempts of a rebuild and close a refused source | `uske/gate.py` | Outcomes, Policies, Journal (the latest states, already read) | IF-03, through the plan that the subcommands pass to it | **no** |
| **Policies** | Read the policies; find a track's playbook by its file name, and refuse a playbooks directory `uske` could not classify | `uske/policies.py`, `uske/playbooks.py` | — | IF-02 | read-only |
| **Journal** | Write one line per decision, append-only and forward-only, to a directory or to immutable segments under an S3 prefix; refuse a line that another run wrote over since this one started; read the journal back for a person | `uske/results.py`, `uske/journal.py`, `uske/decisions.py` | Outcomes | IF-07, IF-08 | yes |
| **Census** | Count the bypass: what is in the registry, minus what went through the gate, then ask for the usage of the suspects only | `uske/census.py` | — | IF-05, IF-09 | yes |
| **Tracker sync** | Send the signed inventories to the vulnerability tracker, after verifying their signature; remove what has left the registry | `uske/dtsync.py` | Policies | IF-06 | yes |

**One circular dependency, deferred.** *Screen* reuses the decision functions of the
*Subcommands*, and the `screen` subcommand imports it in its body, when called: that is what
guarantees that a local screening decides as the steps do. No other: *Outcomes*, *Policies* and
*Census* import nothing from `uske`; the *Journal* depends only on *Outcomes*, and the *Gate* on
three. *Outcomes* is a separate block for this
reason: placed with the *Gate*, it created a cycle — the *Gate* reads the *Journal*, and the
*Journal* writes outcomes.

**The Journal belongs to `uske`, and it is the only block that keeps state** from one screening to
the next; in the cluster, each child writes its own policy's journal. Everything else is recomputed: *Outcomes* and the *Gate* from a report and a plan, the
Census and the Tracker sync from the registry itself.

**What the table says about `DEBT-01`.** The *Input/output* column traces the boundary that the
hexagon requires: only *Outcomes*, the *Gate* and the track table are already on the right side of
it. The Journal and the Policies mix a rule (write only forward, read a track) with reading a file;
the Census and the Tracker sync mix a rule (subtract, plan) with an HTTP call. Bringing the code in
line means separating these two halves in each of the four.
