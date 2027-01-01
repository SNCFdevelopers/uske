# Building Block View

> LEAN level: level 1 only, as a diagram and a table. A block is a group of `uske/` modules, or
> the `deploy/base` workflow; none goes down to file level more than needed — the package has
> flat modules, and most blocks have only one.

## Whitebox Overall System

**Two blocks at the centre, without input/output, and adapters around them.** *Outcomes* and
*Gate* decide; everything else reads, writes or talks to a partner. This is the shape that
[`SDR-0003`](../../adr/local/SDR-0003-architecture.md) aims for, half reached: both are already pure, but
nothing in the directory tree separates the domain from the adapters (`DEBT-01`).

```mermaid
flowchart TD
  WP["Parent Workflow<br><code>uske-screening</code>"]
  WC["Child Workflow<br><code>uske-policy</code>"]
  Sc["Screen<br><code>screen.py</code>"]
  S["Subcommands<br><code>cli.py</code>"]
  P["Gate<br><code>gate.py</code>"]:::pure
  I["Outcomes<br><code>outcomes.py</code>"]:::pure
  Pol["Policies<br><code>policies.py</code>, <code>playbooks.py</code>"]
  Rep["Judged reports<br><code>reports.py</code>"]
  J["Journal<br><code>results.py</code>, <code>journal.py</code>, <code>decisions.py</code>"]
  R["Census<br><code>census.py</code>"]
  Sy["Tracker sync<br><code>dtsync.py</code>"]
  WP -->|"one per policy"| WC
  WP -->|"command line"| S
  WC -->|"command line"| S
  S --> P & I & Pol & J & R & Sy & Rep
  S -.->|"deferred import"| Sc
  Sc --> S & P & Pol & J & Rep
  Rep --> J
  P --> I & Pol & J
  J --> I
  Sy --> Pol
  classDef pure stroke-width:3px
```

Thick border: without input/output. Each arrow is an import dependency, except the three that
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
| **Judged reports** | Name a report after its JSON, keep it with what a person opens, give the citation its line carries, and find the JSON `knock` signs: the one the digest's last judgment cites, if it still matches its name | `uske/reports.py` | Journal (its storage) | IF-03, IF-08 | yes |
| **Census** | Count the bypass: the unstamped images of the registry, and, apart, the stamped ones no journal records as placed; then ask for the usage of the suspects only | `uske/census.py` | — (the journals' lines, already read) | IF-05, IF-09 | yes |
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
Tracker sync from the registry itself, the Census from the registry and the journals.

**What the table says about `DEBT-01`.** The *Input/output* column traces the boundary that the
hexagon requires: only *Outcomes*, the *Gate* and the track table are already on the right side of
it. The Journal and the Policies mix a rule (write only forward, read a track) with reading a file;
the Census and the Tracker sync mix a rule (subtract, plan) with an HTTP call. Bringing the code in
line means separating these two halves in each of the four.
