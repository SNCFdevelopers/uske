# Operate uske

Run the subcommands, screen on your machine, deploy the workflow, and find out why an image was
not placed. Moved from the README.

## Use

```bash
uv run uske --help
```

One subcommand per workflow step, JSON on stdout: `import` (the hand-written lines; see
[The workflow](#the-workflow)), `list`, `prepare`, `pending`, `resolve`, `classify`, `record`,
`approve`, `replay-plan`, `replay-record`, `verdicts`, then `dt-plan`, `dt-publish`, `dt-retire` and `census`. The step subcommands never run
`regis` or `knock`: the workflow runs each in its own image.

Two more are not workflow steps. `screen` runs a whole screening in one command, outside the
cluster, and is the only one that runs `regis` and `knock` (see [Screen locally](#screen-locally)).
`decisions` reads the journal for a person (see
[Why was an image not placed?](#why-was-an-image-not-placed)).
`notify` and `adapt github` tell the owning teams (see [Notify the owners](#notify-the-owners)).

```bash
docker build -t uske .        # the image the workflow runs
mise install --locked         # kind, kubectl, helm and jq at the versions mise.toml pins
mise run bench:up             # kind + Argo Workflows + Zot for Harbor (deploy/kind/up.sh)
mise run bench:screen         # one screening, then watch its Workflows
mise run bench:repair         # on that cluster: buildkitd and two sources to repair (tens of GB)
mise run bench:harbor         # after a screening: a Harbor filled from Zot, for `uske census`
mise run bench:kyverno        # Kyverno, and the images it refuses for want of proof
mise run bench:down
```

The bench also needs Docker, `curl` and `openssl` on the machine. `mise tasks` lists the
`bench:*` tasks; each one calls [`deploy/kind/up.sh`](../../deploy/kind/up.sh).

`uske census` reads Harbor's own API, which Zot does not speak. `bench:harbor` installs a Harbor
next to Zot, copies Zot into it by digest (knock's stamp travels inside each manifest), makes
every project private and creates a census robot in the secret `uske-census`. Then
`kubectl -n uske create -f deploy/kind/census.yaml` counts the bypass. A robot at system level
on all projects with only the `repository` and `artifact` list rights sees every project; scoped
to some projects, it sees those and the public ones, and the census counts no further.

With `--results`, the census also reads the journals, and reports the images `knock` stamped
apart from the unstamped ones:

| Key | What it counts | What to do |
| --- | --- | --- |
| `bypass_stored`, `bypass_in_service` | Images without `knock`'s stamp | Find the team that pushed them, and write a policy |
| `unrecorded` | Stamped images whose policy's journal records neither a placement nor an exception: a direct `knock reconcile` | Find who ran `knock`, and let a screening judge the image |
| `undetermined` | Stamped images the journal cannot settle: placed before it began, or it is absent or unreadable | Read the reason in `caveats` |

`--suspects-out` names the images of the first two rows; its `bypass` key says which kind.

The `regis` and `knock` packages on ghcr.io are public: `up.sh` pulls them without a token.

[`deploy/base`](../../deploy/base) is the workflow; an overlay pins the images and names the repository to
check out.

A policy's `metadata.name` names its journal, its reports and its child Workflow's label: it must
be a DNS-1123 subdomain, at most 63 characters (lowercase letters, digits, `-` and `.`, starting
and ending with a letter or digit). A policy named otherwise is skipped with one `skipped:` line
on stderr, and nothing else: no child, no journal line, and the screening stays green. Watch for
that line. `--policy` refuses such a file with exit 1.

## Screen locally

`uske screen` runs the steps of one child Workflow for each policy, in the same order, with the
same decisions: plan, judge each digest still owed a decision, record, approve, apply, judge the
held images, promote the sound ones, record, then replay a changed playbook on the images already
placed. It writes each decision to the journal before the
placement it allows.

```bash
uv run uske screen --policies policies/ --playbooks playbooks/ --results results/ \
  --work /tmp/screen --transit transit
uv run uske screen --policy policies/redis.yaml --playbooks playbooks/ --results results/ --judge-only
```

- `--policies <dir>` screens every policy, in `uske list` order; `--policy <file>` screens one.
- `--judge-only` plans and judges, prints the verdict lines, and records and places nothing: the
  check for a pull request.
- `--work` holds the plans, reports and lines, laid out like `/work` in the workflow. Unset, a new
  temporary directory is named on stderr and kept: read it to diagnose a failed policy.
- `--transit` names the registry remediated images are held in. Unset, no source is repaired:
  each source to repair is recorded `inconclusive` (`uske/no-transit`), with a warning on stderr.

It runs `regis` and `knock` from `PATH`, without a shell, and reads only the files they write and
their exit codes. Four environment variables change that:

```bash
# A prefix replaces the command name; the arguments are appended.
export USKE_REGIS_CMD="docker run --rm -v $PWD:$PWD ghcr.io/sncfdevelopers/regis:VERSION"
export USKE_KNOCK_CMD="docker run --rm -v $PWD:$PWD --env-file knock.env ghcr.io/sncfdevelopers/knock:VERSION"
# The same knock, holding the key that signs re-judgments. Unset, none is signed.
export USKE_KNOCK_SIGN_CMD="docker run --rm -v $PWD:$PWD --env-file knock-sign.env ghcr.io/sncfdevelopers/knock:VERSION"
# Run by `sh -c`, with USKE_POLICY, USKE_RESULTS and USKE_STEP set, after each step that wrote the journal.
export USKE_AFTER_RECORD='git -C "$USKE_RESULTS" add -A && git -C "$USKE_RESULTS" commit -qm "journal($USKE_POLICY): $USKE_STEP"'
# The URI naming this installation, the source of every journal line; --judge-only does without.
export USKE_INSTANCE=https://uske.example.org
```

`uske` never runs `grype`, and `uske screen` never downloads its database: the caller supplies it.
Without a database, `regis` still exits 0, but the critical CVE rules stay incomplete and a
full-track decision is `inconclusive` (see
[Refreshing the vulnerability database](#refreshing-the-vulnerability-database)). Mount a `grype`
cache in the `regis` container (`~/.cache/grype/db` is grype's default cache, filled by any local `grype db update`) and set four variables:

```bash
export USKE_REGIS_CMD="docker run --rm -v $PWD:$PWD -v $HOME/.cache/grype/db:/grype-db \
  -e GRYPE_DB_CACHE_DIR=/grype-db -e GRYPE_DB_AUTO_UPDATE=false \
  -e GRYPE_DB_MAX_ALLOWED_BUILT_AGE=48h -e GRYPE_CHECK_FOR_APP_UPDATE=false \
  ghcr.io/sncfdevelopers/regis:VERSION"
```

Fill the cache once: run `grype db update` with `GRYPE_DB_CACHE_DIR` set to that directory, or
run `regis` once with `GRYPE_DB_AUTO_UPDATE` left on. A database built more than 48 hours ago is
refused, as in the cluster: refresh the cache before it ages out. In CI, cache that directory
with a daily key, such as `grype-db-$(date -u +%F)`, so each day's first job fills it and the
others reuse it.

`uske` hands the tools the paths it sees: mount the work directory and the results directory
**at the same path** in a tool's container (`-v "$PWD:$PWD"` above, with `--work` and `--results`
under it). A path the container cannot see makes `knock` fail (exit 1) or `regis` give
`inconclusive`, never a placement.

The hook runs after each journal write and before the placement that follows: commit the
journal there, as `base-images` does, and no image is placed without its decision committed. A
hook that fails stops its policy, with nothing more placed.

`USKE_STEP` names the step that just wrote: `record` (the verdicts), `record-approve` (a source
left to repair without a transit), `record-applied` (the placements), `record-held` (the verdicts
on the held images, at the second gate), `record-promoted` (the promotions), `record-replayed` (the
decisions of a replayed playbook) or `record-signed` (the verdicts `knock` signed for them). The hook runs only
after a step that wrote at least one line, so a screening rarely goes through them all: a copy
gives `record` then `record-applied`, a repair through the transit `record`, `record-held` and
`record-promoted`.

On stdout, one JSON object per policy: `policy`, `judged`, `approved`, `ordered`, `promoted`,
`replayed`, `signed` and `outcome` (`ok` or `failed`); with `--judge-only`, the verdict lines. Exit 0 when every policy
went through, whatever its verdicts (`rejected` and `inconclusive` included); 1 when one failed
(a missing tool, a journal write, the hook, `--apply-plan`, `promote`, a replay or `sign-verdicts`), after the others were
screened; 2 for a usage error. A missing tool is checked before anything is written.

Reports are kept at `reports/<policy>/<digest>/<name>.<ext>`, relative to `--results`, where
`<name>` is the sha256 of the JSON `regis` wrote: each judgment has its own name, and a kept report
is never rewritten, unless it no longer matches its name. The date and the run are on the journal line, in `ts` and `run`. The line cites
the Markdown one (the HTML without it, else the JSON) by that relative path, so the journal can
travel in a git repository. `uske` checks the JSON against its
name each time it reads one back, and hands `knock` none that does not match
([`uske/report-altered`](../reference/reasons.md)). To check one yourself, compare `sha256sum` with
its name. The Markdown and the HTML carry the name of the JSON, not their own hash: nothing checks
them.

## The workflow

The `CronWorkflow` starts the parent, `uske-screening`. It checks out the repository once and
fixes its commit, the epoch and the `run` written on every line. Its `import` step then pours the
hand-written lines into the journals (see
[Close or reopen an image by hand](#close-or-reopen-an-image-by-hand)); if it fails, no child is
created. The parent then creates one child Workflow per policy, `uske-policy`, labelled
`uske.io/policy=<name>` and owned by the parent: deleting the parent deletes its children. A failed child does not stop the
others; the parent fails if one did, and names it.

Two ceilings, both 1 in the base and on the kind bench: the parent's `parallelism` (policies at a
time) and the child's (steps at a time, so judgements at a time). They are integers, not
parameters: an overlay sets them with a kustomize patch.

```yaml
patches:
  - target: {kind: WorkflowTemplate, name: uske-screening}
    patch: |-
      - {op: replace, path: /spec/parallelism, value: 20}
  - target: {kind: WorkflowTemplate, name: uske-policy}
    patch: |-
      - {op: replace, path: /spec/parallelism, value: 4}
```

No volume is shared. A child passes its work from step to step as Argo artifacts, and reads and
writes its own policy's journal under the S3 prefix that the `results` parameter names. The
default, `s3://uske/results`, is the bench's bucket: set your own in the overlay. Each step that
writes lines writes them there before the next step starts, so a decision is in the journal before
the placement it allows.

The overlay must provide:

- the artifact repository: the configmap `artifact-repositories`, key `default-v1` (any S3; the
  bench runs RustFS, [`deploy/kind/artifacts.yaml`](../../deploy/kind/artifacts.yaml)). If it
  cannot be reached, nothing is placed;
- the journal's bucket, with versioning **Enabled**. `uske` refuses to write to a bucket without
  it;
- the journal's credentials: the Secret `uske-journal` (keys `accesskey` and `secretkey`) and the
  ConfigMap `uske-journal` (`AWS_ENDPOINT_URL` and `AWS_DEFAULT_REGION`). On the bench, `up.sh`
  creates both, with the artifact repository's keys, and enables versioning on its bucket;
- the installation's name: the key `USKE_INSTANCE` of the ConfigMap `uske-journal`, an absolute
  URI. It is the source of every journal line ([journal events](../reference/journal-events.md)).
  The bench sets `urn:uske:kind`.

A policy's journal is a series of immutable segments,
`<prefix>/<policy>/<UTC timestamp>-<run>-<random>.jsonl`, read in key order. Each write adds one
segment; none is rewritten or deleted. The reports a line cites go under
`<prefix>/reports/<policy>/<digest>/`, before the line. They are named as
[in a local screening](#screen-locally): a policy relaunched under the same `run` never
meets an earlier report.

One writer per journal: the lock `policy-<name>`, which a screening's child holds and a renewal
takes to write, and each `CronWorkflow`'s `concurrencyPolicy: Forbid`. The lock is a namespace resource: run **one namespace per journal
prefix**, or two writers could meet on a journal.

#### The artifact repository fills up

A child's `work`, its judgements and reports go with it (`artifactGC: OnWorkflowDeletion`), a day
after it finishes; the parent's list goes with the parent, when the `CronWorkflow`'s history limit
deletes it. What the parent's summary reads after a child is gone, its `done/` mark, is never
collected by Argo. Add a lifecycle rule on the bucket that expires `runs/` after a few days:

```bash
mc ilm rule add --prefix runs/ --expire-days 7 <alias>/<bucket>   # MinIO client; AWS S3 has the same rule
```

Scope the rule to `runs/`. If the journal shares the bucket, as on the bench, no rule may expire
its prefix or its noncurrent versions: they are the journal's history.

Artifact GC needs the controller's finalizer on each Workflow and the `uske` account's right to
report its GC tasks (Role `uske-executor`).

### Notify the owners

Each child runs `notify` after its policy, failed or not. It sends the policy's new journal lines
to the URLs of the ConfigMap `uske-notify`. Without it, nothing is sent. A sink that fails
never fails the child: the next screening sends the same lines again
([reference](../reference/notify.md)).

```bash
kubectl -n uske create configmap uske-notify --from-literal=USKE_NOTIFY_SINKS=http://uske-github:8080/
kubectl -n uske create secret generic uske-notify --from-literal=token="$(openssl rand -hex 24)"
```

To open GitHub issues, run the adapter next to the workflow, with the same token:

```yaml
containers:
  - name: github
    image: uske   # the image of the workflow
    args: [python, -m, uske, adapt, github, --config, /config/adapter.yaml, --listen, ":8080"]
    env:
      - {name: GITHUB_TOKEN, valueFrom: {secretKeyRef: {name: uske-github, key: token}}}
      - {name: USKE_ADAPTER_TOKEN, valueFrom: {secretKeyRef: {name: uske-notify, key: token}}}
```

Give `GITHUB_TOKEN` `issues: write` on the mapped repositories, never more: a GitHub App
installation is best. Run one replica: the adapter applies one request at a time.

### Know that a policy is no longer screened

A stopped `uske` looks like a healthy one. To be alerted, give the workflow the address of your
OpenTelemetry collector, then build the alert
[Policy not screened](../reference/telemetry.md#policy-not-screened) in your backend:

```bash
kubectl -n uske create configmap uske-telemetry \
  --from-literal=OTEL_EXPORTER_OTLP_ENDPOINT=http://otel-collector:4318
```

When the alert fires, in this order:

1. `argo -n <ns> cron get uske`: resume the `CronWorkflow` if it is suspended.
2. `argo -n <ns> list`: read the `summary` step of the last `uske-screening`, which names the failed
   policies, then the child of that policy.
3. If that child succeeded, the signal was lost on its way: check the address in `uske-telemetry`,
   then the collector's log. The step that sends the signal says why it failed, but its log goes
   with its pod.

### Close or reopen an image by hand

A closure (`placed-by-exception`, `abandoned`, an arbitrated `rejected`) or a reopening
(`uske/reopened`) enters the journal through the policies repository, never by a direct write to
the bucket:

1. In the policies repository, open the file named after the policy file with the extension
   `.journal.jsonl`: `redis.journal.jsonl` next to `redis.yaml`. Create it if it is missing.
2. Append one line, dated when you write it, in exactly this format:

   ```json
   {"ts": "2026-10-10T16:13:29Z", "ref": "<source ref>", "digest": "<source digest>", "state": "inconclusive", "ruleset": "none", "reason": "uske/reopened"}
   ```

   The line of an exception is in [Place an image by exception](#place-an-image-by-exception).

3. Open a merge request, and merge it once it is approved.
4. Wait for the next screening. Its `import` step copies each new line into the journal, dated
   when it imports it (`ts`), with your date kept in `ts_origin` and the screening's name in
   `run`. A line already imported is not imported again. An unreadable file, a state since
   renamed (`quarantine`, now `rejected`), or an exception without a person or a rationale fails
   the screening before any child.

A line merged while a screening runs is not seen by that screening: it judges from the commit it
checked out. The next screening imports the line; in the meantime, the running one may still place
the image.

Outside the cluster, nothing imports on its own. Each journal line is an event, so a flat line
appended to `<results>/<policy>.jsonl` is refused. Run the import yourself, on the journal branch
for the GitHub workflow, then commit:

```bash
uv run uske import --policies policies/ --results results/ --run by-hand \
  --instance https://github.com/<owner>/<repository>
```

### Place an image by exception

A person may decide to place an image that `uske` withholds. The merge of the line is the approval:
nobody places the image by hand. This needs `knock` 0.23.0 or later; an older one refuses the plan.

1. Copy the **source** digest from the GitHub issue, or from `uske decisions <ref>`. A wrong digest
   matches nothing, and nothing says so.
2. Append this line to the policy's `.journal.jsonl` file, as
   [above](#close-or-reopen-an-image-by-hand), and merge it:

   ```json
   {"ts": "2026-10-10T16:13:29Z", "ref": "<source ref>", "digest": "<source digest>", "state": "placed-by-exception", "ruleset": "none", "arbitration": {"by": "<who decided>", "reason": "<why>"}}
   ```

   `by` and `reason` are required: the import refuses the file without them, and says which one is
   missing. **Both are signed on the image**: whoever can pull it reads them, and a public
   transparency log keeps them for good. Name a role rather than a person if that matters.
3. Wait for the next screening. It imports the line, hands the operation to `knock` as an exception,
   and records the digest placed. Outside the cluster, run the import first.
4. Check the result:

   ```bash
   uv run uske decisions <source ref> --results <results> --format text   # a line with `placed`
   knock verify <repository>@<placed digest> --require exception          # who, why and when
   ```

The image is placed, not admitted. It carries no image signature and no passing verdict, so a cluster
that requires one [still refuses it](refuse-without-proof.md).

| Case | What happens |
| --- | --- |
| The tag moves to another digest upstream | The new digest is judged as usual; the exception does not cover it |
| Several tags of the policy point to the digest | All of them are placed |
| The transform only adds to the image | The rebuilt image is placed under the exception |
| The transform alters the image's behavior | Withheld, with a warning: the exception names the source, not the image built |
| An `abandoned` line is merged later | Nothing more is placed; the image already placed stays |

### Renew the verdicts

A verdict has no expiry date: its reader refuses one that is too old. `knock verify --max-age`
tolerates 7 days by default, `knock`'s Kyverno example 720 hours. The `uske-renewal` `CronWorkflow`
analyzes the placed images again before that, and has `knock` sign the new verdicts
([how it works](../explanation/how-it-works.md#verdicts-that-age)). It runs every hour, apart from
the screenings, and needs `knock` 0.24.0 or later and [a key to sign with](#sign-the-re-judgments).

**Set `renew-after` in the overlay**: the base gives it no value, and the Workflow is refused
without one. Put it below the age your strictest reader tolerates, with room for the wait and for
a few failed analyses:

> `renew-after` + (placed images ÷ `limit`) × interval between passes < the age tolerated

`limit` is the number of analyses in one pass, all policies together (default: 50). With 10,000
images, 50 per pass and one pass an hour, a full round takes 200 hours, a little over 8 days: with
a reader that tolerates 30 days, `20d` leaves about a day and a half. With one that tolerates
7 days, raise `limit`.

```yaml
patches:
  - target: {kind: WorkflowTemplate, name: uske-renewal}
    patch: |-
      - {op: add, path: /spec/arguments/parameters/4/value, value: 20d}       # renew-after
      - {op: replace, path: /spec/arguments/parameters/5/value, value: "100"}  # limit
```

Give `uske-renewal` the same `repository`, `policies`, `playbooks` and `results` as
`uske-screening`, and `uske-renewal-policy` the volumes that your patches of `uske-policy` mount:
its steps are those of `uske-policy`, but a volume belongs to the Workflow that runs them. The kind
overlay shows both ([`deploy/kind/kustomization.yaml`](../../deploy/kind/kustomization.yaml)).

The `plan` step prints what is left to do: `due` (images past the age), `selected` (those of this
pass) and `oldest` (the oldest analysis among them). When `due` stays above `limit`, or `oldest`
nears the age tolerated, raise `limit`.

**An unchanged image can come out `FAILED`.** The playbook judges the image as it is now. A rule on
the age of the image itself, such as the freshness rule of the `standard` example (under 90 days),
ends up failing on an image nobody rebuilds. The image stays in the registry; its owners are told.

**The judge reads the placed image**, by digest, in your registry: it needs the right to pull from
it, and the playbook sees that reference, not the source's. A rule on the registry the image comes
from, or on the publisher's signature, must accept your registry too, or the renewal signs
`FAILED`.

| What you see | What to do |
| --- | --- |
| `inconclusive` on a `standing` line | The analysis did not complete. Nothing is signed: the former verdict stays. The next passes try again, after the images that have waited longer. |
| `track '<t>' names no playbook` in the `plan` step | Fix the policy's track. Its images are not renewed until then. |
| The `unreadable` step fails | That policy's journal cannot be read. The others were renewed. |
| `an analysis could not be recorded` | A later line won ([below](#a-record-step-fails-a-later-line-wins)). The other images were signed. |

Outside the cluster, `uske renew` runs one pass, with the environment of
[`uske screen`](#screen-locally). The hook's `USKE_STEP` is then `record-renewed`, and
`record-signed` for the signatures. Do not run it while a screening writes the same journals.

```bash
uv run uske renew --policies policies/ --playbooks playbooks/ --results results/ \
  --renew-after 20d --limit 50
```

On stdout, a first object gives `due`, `selected`, `oldest` and `unreadable`, then one per policy:
`policy`, `renewed` (the analyses, unfinished ones included), `signed` and `outcome`. Exit 1 when a
policy failed, after the others were renewed.

On the kind bench, the `CronWorkflow` is suspended. Start a pass by hand:

```bash
kubectl -n uske create -f deploy/kind/renewal.yaml && kubectl -n uske get wf -w
```

### Change a playbook, or a policy's track

Merge the change, and do nothing more: the next screening judges again every image its plan holds
that `uske` decided under the former playbook, refused ones included, and places what now passes.
Any edit of the file counts, a comment included, so that screening calls `regis` once for each of
these images. Decisions written by hand stay as they are.

It also replays the playbook on the images already placed, from the reports it kept, and has
`knock` sign the new verdicts ([how it works](../explanation/how-it-works.md#images-already-placed)).
An image that no longer passes stays in the registry with a `FAILED` verdict. The signature needs
[a key of its own](#sign-the-re-judgments).

**Before you add a rule that reads a new analyzer**, declare the analyzer in the playbook's
`spec.analyzers`, and let the images be analyzed with it. The reports kept until then lack its
findings: the replay cannot conclude on them, and signs nothing unless another critical rule fails.

| What you see | What to do |
| --- | --- |
| `<n> placed image(s) not replayed` | Read the `replay` step's log. The next screening tries again. |
| `standing` and `inconclusive` in the journal | The playbook could not conclude. The next [renewal](#renew-the-verdicts) analyzes the image, whatever its age. |

### Sign the re-judgments

A replay or a renewal signs a new verdict on an image already placed. `uske` signs it with a key
that only does that. It never uses the admission's: whoever steals this key alone cannot admit an
image ([threat model](https://github.com/SNCFdevelopers/knock/blob/main/docs/explanation/threat-model.md#what-the-separate-re-judgment-key-protects-against)). This needs `knock` 0.24.0 or later.

1. Create a key pair, such as with `cosign generate-key-pair`. Do not reuse the admission's.
2. Create the Secret `uske-verdict-signer`:

   | Key | Value |
   | --- | --- |
   | `KNOCK_ATTEST_SIGNER` | `key`, or `keyless` |
   | `KNOCK_ATTEST_KEY_REF` | The new private key, such as `/keys/verdict/cosign.key`. Not read with `keyless` |
   | `KNOCK_ATTEST_ADMISSION_SIGNER` | Who admits: `{"key": "/keys/admission/cosign.pub"}`, or `{"identity": "…", "oidc_issuer": "…"}` |
   | `COSIGN_PASSWORD` | The password of the new key |

3. Mount the new key, and the **public** half of the admission's, on the `knock-sign` template. Add
   their volumes to `uske-policy` and to `uske-renewal-policy`
   ([the kind overlay](../../deploy/kind/kustomization.yaml) shows both).
4. Make the readers trust the new key for verdicts only, with `KNOCK_ATTEST_VERDICT_SIGNERS`:
   knock's guide *Sign the verdict of a re-judgment* says where, and
   [this guide](refuse-without-proof.md) does it for a cluster. An image signature counts only
   from the admission's key.

With `uske screen` and `uske renew`, set the same variables in the command of
`USKE_KNOCK_SIGN_CMD` ([Screen locally](#screen-locally)).

| What you see | What to do |
| --- | --- |
| `No verdict signed: uske has no key of its own`, or `<n> verdict(s) due, none signed` | Follow the steps above. The decisions are in the journal, and the next screening signs the verdicts due. |
| `<n> verdict(s) not signed` | The `record` step names each image, with `knock`'s reason. The next screening signs again, without another replay. |
| `not-admitted` as that reason | The image has no signature from the signer that `KNOCK_ATTEST_ADMISSION_SIGNER` names. Check that value first: `knock` signs no `PASSED` on an image nobody admitted. |

### A record step fails: a later line wins

Each `record` step gets `--since`, the screening's start. A line that another run wrote on a
digest after that start, or one written straight to the bucket without `run`, wins over this
run's lines on the same digest. The step drops those lines, writes this run's other lines, then
exits 1: nothing more is placed for that policy in this screening.

Only the steps that record before a placement of their digests can lose lines this way: the first
gate's `record` (the verdicts) and `record-approve`, and the second gate's `record` (the verdicts
on the held images). A refused line there means nothing was placed for that digest. The placement
lines, written by `record-applied` and `record-promoted` after `knock` placed the image, are never
refused: a placement is always in the journal.

1. Read the failed step's log. Each refused line reads
   `<policy>: <digest>: <state> (<reason>) of <ts> wins over this run's <state>`: the policy, the
   digest and the line that won.
2. Do nothing more. The next screening judges on the journal as it now stands, winning line
   included.

### Refreshing the vulnerability database

`regis` needs the `grype` vulnerability database, and no evaluation downloads it. The
`grype-db` `CronWorkflow` runs every 6 hours, in the `regis` image: it compares the latest
database Anchore publishes with the pointer `grype-db/current.json` in the artifact repository,
exits in about 15 seconds when nothing is newer, and otherwise imports the new database and
uploads it as `grype-db/current.tar.zst` (about 530 MB), then the pointer. A refresh takes about 3.5
minutes. Each `regis-analyze` step unpacks the archive (about 13 seconds) and runs `grype` with
`GRYPE_DB_AUTO_UPDATE=false`. A failed refresh uploads nothing: the previous keys stay.

`grype` refuses a database built more than 48 hours ago (`GRYPE_DB_MAX_ALLOWED_BUILT_AGE=48h`),
and an absent or unreadable one. `regis` still exits 0, with an error in `results.cve`, and the
critical CVE rules stay incomplete. What follows depends on the track:

| Track | Effect |
|--------|--------|
| Full (the CVE rules are `critical`) | The decision is `inconclusive`, with the reason of the first critical CVE rule (its criterion, such as `cve/cve-matching` in `standard`): nothing is placed |
| Light (D-05, CVEs informative) | The decision does not change |

- **After you upgrade the `regis` image**, refresh by hand: a new `grype` can change the database
  schema, and the archive in the repository was built by the old one. In a cluster, run
  `argo -n <ns> submit --from cronwf/grype-db`.
- **When the full track goes `inconclusive` on its CVE rules across the board**, look at the
  `grype-db` runs first (`argo -n <ns> list`), and at when the database was built. Anchore not
  publishing for more than 48 hours has the same effect, by design. No alert exists yet.
- **The artifact repository's bucket must exist before the first refresh.** An optional input in
  a missing bucket is an error, not an absent artifact. The bench's `up.sh` creates it.

On the bench, the `grype-db` `CronWorkflow` is suspended. `up.sh` fills the database once before it
announces the bench ready. After a pause of more than 48 hours, refill it by hand:

```bash
kubectl -n uske create -f deploy/kind/grype-db.yaml
```

### Send the unsigned SBOMs of a test registry

By default, `dt-plan` and `dt-publish` accept only what the placer signed. To join, once, the
inventory of a registry without a signer, name its host on both commands. `regctl` must be on the
`PATH` and logged in to that registry; the `uske` image does not carry it.

```bash
HOST=registry.example:5000
knock audit --signed --sbom > audit.json
uv run uske dt-plan --audit audit.json --policies policies/ --unverified-registry "$HOST" > plan.json
jq -c '.send[] | select(.unverified)' plan.json   # then, for each item:
uv run uske dt-publish --ref <ref> --digest <digest> --project <project> --version <version> \
  --tags '<tags, as the JSON array>' --uuid <uuid> --unverified-registry "$HOST"
```

- Pass the item's tags unchanged: `sbom:unverified` is what makes `dt-publish` read the raw
  CycloneDX referrer. Without it, the attestation is verified as usual.
- Another host than the image's fails with exit 1, and nothing is sent.
- Do not run the plan's `retire` list: it names every tracked version absent from this audit.
- The deployed `dt-sync` never passes the option. If it feeds the same Dependency-Track, its next
  run makes these versions inactive: use a separate instance, or suspend it for the time of the join.

### Why was an image not placed?

The journal lives under the S3 prefix of the `results` parameter. Read it from a throwaway pod in
the namespace where the `CronWorkflow` runs, with the image it runs and the journal's credentials:

```bash
NS=uske IMAGE=ghcr.io/sncfdevelopers/uske:VERSION REF=docker.io/library/redis:7.2.8 RESULTS=s3://uske/results
kubectl -n "$NS" run uske-decisions --rm -i -q --restart=Never --image="$IMAGE" --overrides='{
  "spec": {
    "containers": [{
      "name": "uske-decisions", "image": "'"$IMAGE"'",
      "args": ["decisions", "'"$REF"'", "--results", "'"$RESULTS"'", "--format", "md"],
      "env": [
        {"name": "AWS_ACCESS_KEY_ID", "valueFrom": {"secretKeyRef": {"name": "uske-journal", "key": "accesskey"}}},
        {"name": "AWS_SECRET_ACCESS_KEY", "valueFrom": {"secretKeyRef": {"name": "uske-journal", "key": "secretkey"}}}
      ],
      "envFrom": [{"configMapRef": {"name": "uske-journal"}}]
    }]
  }
}'
```

From a workstation that reaches the bucket, set `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`,
`AWS_ENDPOINT_URL` and `AWS_DEFAULT_REGION`, then run
`uv run uske decisions "$REF" --results s3://<bucket>/<prefix> --format md`. Without credentials, the command
names the variables to set.

Paste the output into the ticket: a Mermaid timeline per image, then the full table, with the
rule that refused it and who decided an exception. References are matched in full; a short one
(`redis:7.2.8`) gets the full ones suggested. The lines the command writes on stderr (the
journals it read, a suggestion) may show up before the Markdown: leave them out of the ticket.
A decision is in the journal as soon as its `record` step ends, before the placement it allows.

Each line's state and reason are explained in [`docs/reference/reasons.md`](../reference/reasons.md).

For the auditor, the same pod with other arguments:
`decisions --state placed-by-exception,abandoned --since 2026-09-01 --results s3://<bucket>/<prefix> --format md`.

## Migrate the journal from the volume

Earlier versions kept the journal on a `ReadWriteOnce` volume. Copy it to the S3
prefix once, before the first screening that writes there. The copy keeps every line as it is
(only `report` loses its `/results/` prefix) and every report. A rerun copies nothing twice.

1. Suspend the screenings:

   ```bash
   NS=uske
   argo -n "$NS" cron suspend uske
   ```

2. Wait until no Workflow runs: `argo -n "$NS" list --running` shows none. A pod that still holds
   the volume keeps the Job below in `ContainerCreating`.
3. Copy [`deploy/kind/migrate-journal.yaml`](../../deploy/kind/migrate-journal.yaml). Set your
   `uske` image (one that has `uske import --from-results`) and drop `imagePullPolicy: Never`,
   which is for the kind bench. In `args`, set the `--results` destination to your prefix. Set
   `claimName` to your overlay's PersistentVolumeClaim.
4. Run it and wait for it to complete:

   ```bash
   kubectl -n "$NS" create -f migrate-journal.yaml
   kubectl -n "$NS" wait --for=condition=complete job/uske-migrate-journal --timeout=10m
   kubectl -n "$NS" logs job/uske-migrate-journal
   ```

   The log is one JSON array: `{"policy": …, "imported": …}` per policy, then `{"reports": …}`.
   The Job does not retry (`backoffLimit: 0`): if it fails, `kubectl wait` only returns at its
   timeout. Read `kubectl -n "$NS" logs job/uske-migrate-journal` for the error. To run it again,
   delete the Job first.
5. Check the copy: read a few images you know with `uske decisions --results s3://<bucket>/<prefix>`,
   as in [Why was an image not placed?](#why-was-an-image-not-placed).
6. Deploy the new `WorkflowTemplate`. This version's `deploy/base` no longer declares the
   PersistentVolumeClaim `uske-results`. With a pruning deploy (`kubectl apply --prune`, Argo CD),
   deploying it deletes the volume and its data: declare the claim in your overlay until you no
   longer need a rollback, then remove it there.
7. Resume the screenings:

   ```bash
   argo -n "$NS" cron resume uske
   ```

To roll back:

1. Suspend the screenings and wait until no Workflow runs, as in steps 1 and 2.
2. Deploy the previous `WorkflowTemplate`.
3. Run the same Job in the other direction, so the volume gets what was written to the bucket
   since the migration. Set `args` to
   `[import, --from-results, s3://<bucket>/<prefix>, --results, /results]`, and mount the volume
   **read-write**: remove `readOnly: true` from both the `volumeMounts` entry and the
   `persistentVolumeClaim`. Lines and reports already on the volume are not copied again.
4. Resume the screenings.
