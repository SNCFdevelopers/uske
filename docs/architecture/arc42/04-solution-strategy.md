# Solution Strategy

> LEAN level: what was chosen and the rationale in one line. The full reasoning is in the named
> ADR; a line without an ADR is a decision that does not have one yet.

**A command chainer that fails closed.** Each step of a screening is a short `uske` subcommand —
it reads files, decides or calls an HTTP API, writes JSON — and the scheduler chains them. Outside
the cluster, `uske screen` chains the same decisions in the same order, in one process. `uske` keeps no state in
memory from one step to the next: what passes from one step to the next is a file, and what remains
after the screening is a line in the journal. Anything that is not a readable verdict places
nothing; it is `inconclusive` — not refused, judged again at the next screening.

## Technical choices

| Topic | Choice | Rationale | Where |
|-------|--------|-----------|-------|
| Language | Python ≥ 3.12 | One of the three that the method recommends; the one used by `regis` and `knock`, so one toolchain for all three repositories | [`SDR-0004`](../../adr/local/SDR-0004-languages.md) |
| Chaining | Argo Workflows: one `CronWorkflow`, a parent Workflow that creates one child Workflow per policy, one subcommand per step; outside the cluster, the `uske screen` verb | Replay, retries and the trace of each step come from the tool, not from `uske`; a policy replays alone; a workstation or a CI judges without copying the steps | the scheduler: **no ADR** — `DEBT-07`; the fan-out and the verb: [`SDR-0024`](../../adr/local/SDR-0024-repartition-sans-fusion.md) |
| Integration | `regis` and `knock` at their own workflow steps, through files; in `uske screen` only, started by `uske` by their command line, which a prefix can move (`USKE_REGIS_CMD`, `USKE_KNOCK_CMD`, `USKE_KNOCK_SIGN_CMD`); Harbor and Dependency-Track over HTTP, with the standard library | Share neither code nor image with the chained tools; a single runtime dependency (`pyyaml`) | *Architecture Constraints*; `SDR-0024` |
| Persistence | In the cluster, immutable JSON Lines segments under a prefix of a versioned S3 bucket, one segment per write, written by each child for its own policy; the hand-written lines enter through the policy repository. Off the cluster, one JSON Lines file per policy | A segment is never rewritten, and the bucket's version history shows any overwrite or deletion; the journal is still read, copied and contested without a server of its own | [`SDR-0016`](../../adr/local/SDR-0016-journal-et-transit.md), [`SDR-0018`](../../adr/local/SDR-0018-journal-run.md); the storage in the cluster: [`SDR-0025`](../../adr/local/SDR-0025-journal-en-segments.md); off the cluster: [`SDR-0023`](../../adr/local/SDR-0023-workflow-github.md) |
| Code structure | Hexagonal: the domain without input/output | An agent changes and tests a rule without a running environment | [`SDR-0003`](../../adr/local/SDR-0003-architecture.md) — not met, `DEBT-01` |
| Validation | `pydantic` at the boundaries, JSON Schema for files | A missing field becomes a named error, not a silent default | [`SDR-0005`](../../adr/local/SDR-0005-validation.md) — met, `DEBT-02` closed |

## Approach per quality goal

| Goal | Main mechanism | Where |
|------|----------------|-------|
| 1. **Safety** `#safe` | **Fail closed**: a missing or unreadable report becomes `inconclusive` (`outcomes.py`, D-23 of the reference dossier). Only direct placement is returned to the placer, plus remediation required when `uske` orders a remediation (the rules its playbook tags `curable`, `playbooks.CURABLE`). The placer applies an operation only if its source digest has not changed since the plan (`gate.py`, D-30). What it rebuilds goes through a **second gate**, from a mandatory transit. | `SDR-0016`; *Runtime View* R-2, R-3; QS-01, QS-02 |
| 2. **Contestability** `#secure` | **An append-only journal that only moves forward**: a line older than the last one for the same digest is not written. Each line carries its state, its playbook, its reason and its screening (`run`); `uske decisions` makes them readable. | `SDR-0016`, `SDR-0018` |
| 3. **Operability** `#operable` | **Separate, replayable steps**: JSON on output, exit code 0 for any business outcome and 1 for a technical failure, which Argo replays. Each policy has its own child Workflow: it replays alone, and its failure does not stop the others. The one-way journal makes a replay have no effect on what is already written; an image held without a verdict is retried three times at most. | *Runtime View* R-4; *Deployment View*; QS-05, QS-06 |
| 4. **Thinness** `#flexible` | **Nothing to judge, nothing to place**: `uske` holds no business table. A track names its playbook file, and the playbook says which tiers accept (`accepts`), which refusal the others are (their `id`) and which rule a remediation cures (`curable`). The other tools are known only by their command line or their API. | *Architecture Constraints* |

**Safety already costs some Thinness, and that is intended**: `gate.py` counts the attempts itself
and closes a source whose rebuild was refused, which a `uske` reduced to a simple chain would not
do. The ranking of the goals allows it; row 4 of *Quality Goals* announced it.
