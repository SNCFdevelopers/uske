# Deployment View

> LEAN level. **`uske` is not deployed anywhere today** (README, *Status*): what runs is the local
> test bench and the GitHub bench of this repository. This section describes the two environments a
> screening can run in — a Kubernetes cluster with Argo Workflows, from
> [`deploy/base`](../../../deploy/base), and a GitHub Actions runner, from the reusable workflow
> [`extra-screen.yml`](../../../.github/workflows/extra-screen.yml) — and then what the bench adds to
> the first. Production will be written with its first overlay.

## Infrastructure Level 1 — Kubernetes cluster

A Kubernetes namespace, with Argo Workflows. Nothing else runs permanently: each screening is a
series of pods that die with it.

```mermaid
flowchart LR
  subgraph ns["Kubernetes namespace, with Argo Workflows"]
    c1["CronWorkflow <code>uske</code><br>every 5 min, Forbid"]
    c2["CronWorkflow <code>dt-sync</code><br>every 15 min"]
    c3["CronWorkflow <code>grype-db</code><br>every 6 h, Forbid"]
    c4["CronWorkflow <code>uske-renewal</code><br>every hour, Forbid"]
    wr["Renewal Workflows<br><code>uske-renewal</code>, then<br><code>uske-renewal-policy</code>, one per policy"]
    gd["Workflow <code>grype-db</code><br>regis image"]
    wt["Parent Workflow<br><code>uske-screening</code>"]
    wc["Child Workflows<br><code>uske-policy</code>, one per policy"]
    pp["Parent pods<br>checkout, import, list, summary"]
    pods["Child step pods<br>uske, regis, knock, git images"]
    work[("<code>work</code> 1 Gi RWO<br>the parent's checkout and list")]
    sec["Secrets<br><code>uske-repository</code>, <code>uske-harbor</code>,<br><code>uske-knock</code>, <code>uske-verdict-signer</code>,<br><code>uske-dt</code>, <code>uske-journal</code>"]
    c1 --> wt --> pp
    wt -->|"creates, Role <code>uske-children</code>"| wc --> pods
    c4 --> wr --> pods
    c2 --> pods
    c3 --> gd
    pp --- work
    sec -.->|"environment"| pods
  end
  pp & pods <-->|"artifacts"| art[("Artifact repository<br>S3")]
  pp & pods <-->|"journal segments, reports"| res[("Journal<br>prefix of a versioned S3 bucket")]
  gd -->|"<code>grype-db/current.tar.zst</code>, <code>current.json</code>"| art
  gd -->|"HTTPS"| anchore["Anchore<br>grype database"]
  pods -->|"HTTPS"| git[("Policy repository")]
  pods -->|"HTTPS"| reg[("Registry")]
  pods -->|"HTTPS"| dt["Dependency-Track"]
```

| Element | What it carries | Setting that matters |
|---------|-----------------|----------------------|
| `CronWorkflow` `uske` | One screening every 5 minutes | `concurrencyPolicy: Forbid`: never two screenings at once |
| `WorkflowTemplate` `uske-screening` (parent) | The commit, the epoch and the `run` of a screening; the import of the hand-written lines; one child Workflow per policy, created by a `resource` template that owns it; the summary | `parallelism: 1`, the ceiling of policies at a time, which the overlay sets with a kustomize patch; a failed child does not stop the others |
| `WorkflowTemplate` `uske-policy` (child) | The steps of R-1 to R-4, for one policy, which write its journal directly | `parallelism: 1`, the ceiling of judgements at a time, set the same way; one lock per policy, across all the screenings of the namespace; two retries per container step; deleted a day after it ends (`ttlStrategy`), pods deleted on success (`podGC`) |
| `WorkflowTemplate`s `uske-renewal`, `uske-renewal-policy`, and `CronWorkflow` `uske-renewal` | The renewal of R-7: one child per policy with an image to analyze again, whose steps are those of `uske-policy`, referenced | Every hour, `concurrencyPolicy: Forbid`; `renew-after` has no default and is set by the overlay; `limit`, 50 analyses a pass for the whole fleet; the policy's lock is held only to write; suspended on the bench |
| `WorkflowTemplate` and `CronWorkflow` `grype-db` | The `grype` vulnerability database, refreshed in the `regis` image: compare Anchore's latest build with the pointer, and only if newer import it, pack it and upload it | Every 6 hours, `concurrencyPolicy: Forbid`; a run with nothing new ends in about 15 seconds; a failed run uploads nothing; suspended on the bench |
| `CronWorkflow` for `dt-sync` | The tracker sync (IF-06) | Every 15 minutes |
| Volume `work`, 1 Gi, `ReadWriteOnce` | The checked-out repository and the list of policies, for the parent only. The PVC `uske-results` is no longer declared in the base; an overlay that may need a rollback declares it itself (see `operate.md`, step 6 of the migration) | Created and destroyed with each screening; no child mounts it |
| Artifact repository | The database `grype-db/current.tar.zst` (about 530 MB) and its pointer `grype-db/current.json`, outside `runs/` and kept by artifact GC; read by each `regis-analyze` step, which refuses a database built more than 48 hours ago. A child's work from step to step (`work`), and its success mark (`runs/<run>/done/<policy>`) | Provided by the overlay: configmap `artifact-repositories`, key `default-v1`; unreachable, nothing is placed. A child's work goes with it (`artifactGC`); the marks stay: a lifecycle rule on the bucket's `runs/` expires them |
| Journal prefix, the `results` parameter (`s3://<bucket>/<prefix>`) | The journal, one series of immutable segments per policy (`<prefix>/<policy>/<UTC timestamp>-<run>-<random>.jsonl`), and the reports the lines cite (`<prefix>/reports/<policy>/<digest>/`) | Outlives the screenings. Each write adds a segment under `If-None-Match: *`; nothing is rewritten or deleted. Versioning must be `Enabled`, or `uske` refuses to write. One writer per journal: the child's lock and `Forbid`; one namespace per prefix, since the locks are namespace resources |
| ConfigMap and Secret `uske-telemetry` | The `OTEL_*` variables of the child's `done` step, which tells a collector that the policy went through ([telemetry](../../reference/telemetry.md)) | Both optional: without an endpoint, nothing is sent |
| Service account `uske` | The screening pods | Two permissions: report step outputs and artifact GC tasks to Argo (`uske-executor`); create, read and watch `Workflow`s, and update their finalizers, which `blockOwnerDeletion` requires on OpenShift (`uske-children`) |
| Secrets | `uske-repository` (repository token), `uske-harbor` (registry credentials), `uske-knock` (the placer's credentials and signing key), `uske-verdict-signer` (the key of the re-judgments), `uske-dt` (Dependency-Track), `uske-journal` (the journal's S3 keys, with the ConfigMap `uske-journal` for its endpoint and region) | Read through the environment of only the containers that need them; none is a workflow parameter |

**Block mapping.** The *Parent Workflow* is `uske-screening` and its two `CronWorkflow`s; the
*Child Workflow* is `uske-policy`. The renewal's two templates run the same blocks. The *Subcommands*, *Outcomes*, the *Gate*, the *Policies*, the
*Journal* and the *Tracker sync* run in the `uske` image, one pod per step; the *Journal* writes
to the S3 prefix from the parent's `import` and each child's `record` steps (`record`, `record-approve`,
`record-applied`, the second gate's `record`, `record-promoted`); `approve` only reads it. *Screen* runs in no workflow: it is the
verb of the workstation and the CI. The *Census* is in the same image but **is scheduled by no workflow**: it is run by hand. `regis` and `knock` run in their
own images, pinned by digest in the overlay. The `grype-db` Workflow also runs in the `regis` image,
so the database is built by the same `grype` version as its readers; no volume is shared.

**TLS.** `uske` terminates none: it is a client of each partner. Harbor and Dependency-Track are
reached through the URLs that the overlay gives; encryption is their concern. The repository is
cloned over HTTPS.

**What serves Operability here**: step retries, the ban on two simultaneous screenings, fresh work
for each child — a replay never finds the state of another one —, and a journal that a replay
writes to without doubling anything: a retried `record` or `import` writes no line twice.

## Infrastructure Level 1 — GitHub Actions runner

A policy repository on GitHub calls the reusable workflow
[`extra-screen.yml`](../../../.github/workflows/extra-screen.yml) once per policy. Each call is two
jobs on a GitHub-hosted runner (`ubuntu-latest`) that die with it: nothing runs permanently, no
cluster, no volume. The same verb, `uske screen`, decides as on a workstation.

```mermaid
flowchart LR
  caller["Caller workflow<br>policy repository<br><code>schedule</code>, <code>workflow_dispatch</code>…"]
  subgraph runner["GitHub-hosted runner, one per call"]
    nj["Job <code>name</code><br>reads <code>metadata.name</code>"]
    sj["Job <code>screen</code><br><code>uske screen --policy</code>"]
    bk["<code>buildkitd</code><br>privileged, 127.0.0.1:1234"]
    rg["<code>regis</code> container<br>runner uid"]
    kn["<code>knock</code> container<br>runner uid"]
    res[("<code>$RUNNER_TEMP/uske-results</code><br>clone of the journal branch")]
    sj -->|"<code>docker run</code>"| rg & kn
    kn -->|"BUILDKIT_HOST"| bk
    sj --- res
  end
  caller -->|"<code>uses:</code> … <code>@v0.N</code>"| nj --> sj
  res -->|"push after each write, and at the end"| jb[("Branch <code>uske-journal</code><br>of the policy repository<br>journal and cited reports")]
  sj -->|"<code>reports.tar</code>"| art[("Run artifact<br><code>uske-reports-&lt;name&gt;</code>")]
  sj <-->|"<code>grype-db-&lt;day&gt;</code>"| cache[("Actions cache")]
  kn -->|"HTTPS"| reg[("Registry<br>GHCR, the only one the workflow logs in to")]
  rg -->|"HTTPS"| reg
  kn -->|"keyless signing"| sig["Sigstore Fulcio and Rekor<br>public"]
```

| Element | What it carries | Setting that matters |
|---------|-----------------|----------------------|
| Job `name` | The policy's `metadata.name`, read by `uske list` | `contents: read`; fails if the path names no policy, or more than one |
| Job `screen` | A whole screening of one policy, by `uske screen` | `contents`, `packages` and `id-token: write`, granted by the caller; one lock per policy name (`concurrency`), at most one run waiting |
| `regis` and `knock` containers | The judge and the placer, each in its image, started by `uske` through `USKE_REGIS_CMD`, `USKE_KNOCK_CMD` and `USKE_KNOCK_SIGN_CMD` | Versions pinned in the workflow, followed by Renovate; host network, runner uid, the work directory under `$RUNNER_TEMP` mounted at the same path |
| `buildkitd` container | Rebuilds, by `transform:` and by remediation | Privileged, published on `127.0.0.1` only; acceptable on a throwaway hosted runner |
| Branch `uske-journal` | The journal, one file per policy, and the reports its lines cite, each committed with the first line that cites it | Cloned under `$RUNNER_TEMP`, outside the caller's checkout; born orphan by an empty commit, written only by the hook (`USKE_AFTER_RECORD`) and the final push, three rebases at most; never protected against the workflow |
| Run artifact | A copy of the reports this run wrote, as one `reports.tar` that keeps the paths the journal lines cite | Re-running the job deletes the copy of its earlier attempt, not the reports on the branch (RISK-13); `report-retention-days`, 90 by default and at most on a public repository |
| Actions cache | The `grype` database, one per UTC day, shared by the judgements of a run | Filled once by `grype db update` when empty, and saved at once, before the screening, so a failed screening does not lose it; `GRYPE_DB_AUTO_UPDATE=false` in `regis` |
| Credentials | The registry token (secret `registry-token`, else `GITHUB_TOKEN`) for `ghcr.io`, the only registry the workflow logs in to, in `config.json`, mounted read-only in `regis` and `knock`; the journal token only in the hook's git calls; the signing identity (the run's OpenID Connect token, which Sigstore's certificate authority, Fulcio, turns into a certificate, logged in its public transparency log, Rekor) or the `cosign-key`, in `knock` only | No input is interpolated into a script; secrets cross into a container by name only |

**Block mapping.** *Screen* runs in the `screen` job, and through it the *Subcommands*, *Outcomes*,
the *Gate*, the *Policies* and the *Journal*, in one process installed from the tag of the called
workflow. There is no *Parent Workflow* or *Child Workflow*: the caller's job is the unit,
one per policy, and the journal is pushed from the job itself. The *Tracker sync* and the *Census*
do not run here.

**TLS.** As in the cluster, `uske` terminates none. `buildkitd` listens in cleartext, on the
runner's loopback only.

**What serves Operability here**: a failed run is replayed from GitHub's interface, for one policy;
a run that finds the journal already holds a decision judges nothing again; a push refused after a
placement is caught by the final push, and the job fails rather than lose the line. Design and
trade-offs: change `github-action`, D1 to D7.

## Infrastructure Level 2

### Local test bench (`deploy/kind`)

`deploy/kind/up.sh` sets up a kind cluster, Argo Workflows, and Zot in place of Harbor (TLS, with a
self-signed certificate authority that each tool receives through `SSL_CERT_FILE`). The
`CronWorkflow` is suspended there: screenings are started by hand. `regis` 0.48.0 and `knock`
0.24.0 are pinned there by digest. An S3 gateway (RustFS) holds the artifact repository there,
with the `artifact-repositories` configmap; both ceilings stay at 1, and its patches target the
parent's and the child's templates. `up.sh repair` adds `buildkitd` and two sources to remediate;
`buildkitd` listens **in cleartext** on the cluster network there, which is acceptable only for a
throwaway cluster (RISK-06). `up.sh kyverno` adds Kyverno with `knock`'s policy, and checks which
images the cluster starts and which it refuses
([guide](../../how-to/refuse-without-proof.md)).
