# Screen from GitHub Actions

This guide shows how to screen one policy from a policy repository, with the reusable workflow
`SNCFdevelopers/uske/.github/workflows/extra-screen.yml`. The workflow runs `uske screen` on a
GitHub-hosted runner, and writes the journal and the reports its lines cite to a branch of your
repository. For every input, see the [reference](../reference/screen-workflow.md).

To run the same screening on a workstation, see [Screen locally](operate.md#screen-locally).

## Before you start

- A repository that holds your policies and playbooks.
- A destination on GHCR. In this version the workflow logs in to `ghcr.io` only (see
  [Authenticate to the registry](#authenticate-to-the-registry)).
- A policy whose `metadata.name` is a valid name (see [operate uske](operate.md)).

## Call the workflow

Add `.github/workflows/screen.yml` to your repository. The caller chooses the trigger. This one
screens every day and on demand:

```yaml
name: screen

on:
  schedule:
    - cron: "17 3 * * *"
  workflow_dispatch:

permissions: {}

jobs:
  screen:
    permissions:
      contents: write
      packages: write
      id-token: write
    uses: SNCFdevelopers/uske/.github/workflows/extra-screen.yml@v0.16
    with:
      policy: policies/x.yaml
      registries: '{"ghcr": {"host": "ghcr.io"}, "transit": {"host": "ghcr.io/<owner>/uske-transit"}}'
      transit: transit
```

The workflow checks out your repository itself. Add no checkout step and no other step to the job.
You can also trigger on `push` to your policies.

Your job must grant the three permissions, because a reusable workflow cannot hold more than its
caller gives it. All three are always required, even if you pass `registry-token`, because the
workflow's job declares them:

| Permission | Why |
| --- | --- |
| `contents: write` | Pushes the journal to its branch. |
| `packages: write` | Lets the placer push images to GHCR. |
| `id-token: write` | Lets the placer sign without a key. GitHub rejects the call without it, even if you sign with a key. |

An organization policy can cap job permissions. If the run fails on permissions, check
Settings, Actions, General, Workflow permissions, in the organization and in the repository.

One run screens one policy. To screen several, call the workflow once per policy: add one job each,
or use a matrix over the policy paths.

```yaml
jobs:
  screen:
    strategy:
      matrix:
        policy: [policies/x.yaml, policies/y.yaml]
    permissions:
      contents: write
      packages: write
      id-token: write
    uses: SNCFdevelopers/uske/.github/workflows/extra-screen.yml@v0.16
    with:
      policy: ${{ matrix.policy }}
      registries: '{"ghcr": {"host": "ghcr.io"}}'
```

## Write the policy

The policy says where images land. A destination names a registry by its key in `registries`, and
a `project` and `repository` under it. This destination pushes to `ghcr.io/<owner>/uske-example/alpine`:

```yaml
apiVersion: knock.io/v1alpha1
kind: MirrorPolicy
metadata:
  name: example-alpine
  labels:
    admission-track: standard
spec:
  artifactType: image
  source: {registry: docker.io, repository: library/alpine}
  imports:
    - name: v3
      tags: {includeRegex: "^3\\.22\\.[0-9]+$"}
      destinations: [{registry: ghcr, project: <owner>, repository: uske-example/alpine}]
```

GHCR needs the owner and every path lowercase.

## Name your registries

`registries` is the JSON that knock reads as `KNOCK_REGISTRIES`. Put no credentials in it: it is a
plain input, visible in the logs.

The keys are free names. The policy's destinations and the `transit` input refer to them by key. In
the example above, the policy uses `ghcr`, and `transit` is `transit`. A `host` can carry a path, such
as `ghcr.io/<owner>/uske-transit`.

For a plain GHCR destination, `{"ghcr": {"host": "ghcr.io"}}` is enough. The owner goes in the
policy's `project`, not in the host. The workflow does not change case: write the owner in lowercase.

## Repair images with a transit registry

Set `transit` only if a policy has `remediate:` steps. The transit registry is where a repaired
image waits for the judge before it moves to its destination. Without `transit`, each source to
repair is recorded `inconclusive` (`uske/no-transit`). An unused transit is harmless.

Pick a registry whose host and path differ from every destination. Knock rejects a staging registry
that shares its host and path with a destination. On GHCR, use a separate repository path, such as
`ghcr.io/<owner>/uske-transit`, as the example above does.

## Point repairs at package mirrors

If a policy uses `rewritePackageSources`, name the mirrors in `package-mirrors`. The value is the
JSON that knock reads as `KNOCK_TRANSFORM_PACKAGE_MIRRORS`:

```yaml
      package-mirrors: '{"public": {"apt": "http://deb.debian.org", "apk": "https://dl-cdn.alpinelinux.org"}}'
```

Give the host only. Knock keeps the path of the original source, so a mirror URL with a path doubles
it. Without this input, such a source ends up rejected (`uske/remediation-undeclared`).

## Use your own playbooks

The workflow reads playbooks from `playbooks/` in your repository. Set `playbooks` to use another
directory:

```yaml
      playbooks: ci/playbooks
```

A policy's track names its playbook: a policy labelled `admission-track: standard` is judged with
`<playbooks>/standard.yaml`. Each file at the root of the directory is one track, as in
[`examples/github/playbooks`](../../examples/github/playbooks):

```text
playbooks/
  standard.yaml         # track standard
  derogation.yaml       # track derogation
  redistribution.yaml   # track redistribution
  repair-demo.yaml      # track repair-demo, for this repository's repair demonstrations
```

`uske` orders a repair only when every critical rule that failed is tagged `curable`. In the
example's `standard.yaml`, `no-root` is critical and not `curable`. An image that declares no user is
then never repaired. `repair-demo.yaml` makes that rule a warning.

To add a track, add its file. Mark each tier that lets an image in with `accepts: true`, and give
every other tier the `id` `remediation-required` or `rejected`:

```yaml
tiers:
  - id: direct-placement
    accepts: true
```

`uske` places an image only when `regis` concludes that it is accepted. It also reads the rules
tagged `curable`, the ones a remediation can fix (see [how it works](../explanation/how-it-works.md)).

When the playbooks are wrong:

- If the directory is missing, or a file at its root is not a `kind: Playbook`, has no
  accepting tier, or has another tier without one of these `id`s, the job fails (exit 1) before anything is judged or placed.
- If a policy names a track that has no file, its images are not evaluated. Each one is recorded
  `inconclusive` with the reason `uske/unknown-track`, nothing is placed, and the run stays green
  (see [journal states and reasons](../reference/reasons.md)).

## Authenticate to the registry

In this version the workflow logs in to `ghcr.io` only. Destinations on another registry, and
sources that need a login (a private registry, or Docker Hub beyond its anonymous pull limits), are
not supported yet.

By default the workflow logs in to `ghcr.io` as the user who started the run, with `GITHUB_TOKEN`.
That works for a demonstration.

The token reaches the judge and the placer, because both need to read and push images. `GITHUB_TOKEN`
here also carries `contents: write`, so a compromised tool could write to your repository. Beyond a
demonstration, give the workflow a token that can only manage packages:

```yaml
    with:
      registry-username: my-bot
    secrets:
      registry-token: ${{ secrets.REGISTRY_TOKEN }}
```

Set `registry-username` to the owner of the token. Left empty, it is the actor of the run. The token
is a personal access token with the scopes `write:packages` and `read:packages`.

With `GITHUB_TOKEN` on GHCR, a package that already exists and is not linked to your repository can
refuse the push. In the package settings, under Manage Actions access, add your repository with the
write role.

GHCR sets visibility per package, and a new package is usually private. Change it in the package
settings if consumers must pull without a login.

## Sign the placed images

By default the placer signs without a key, with the OIDC identity of the run. The signatures go to
the public Fulcio and Rekor services, so the name of every placed image appears in a public
transparency log. You need no secret for it.

To keep names out of a public log, give the workflow a cosign key:

```yaml
    secrets:
      cosign-key: ${{ secrets.COSIGN_KEY }}
      cosign-password: ${{ secrets.COSIGN_PASSWORD }}
```

Keep `id-token: write` in the caller even then.

When a playbook changes, the verdicts of the images already placed are signed again, with a key of
their own. Give a second cosign key, different from `cosign-key`:

```yaml
      verdict-key: ${{ secrets.VERDICT_KEY }}
      verdict-password: ${{ secrets.VERDICT_PASSWORD }}
```

Without it, none is signed: the run fails once such a verdict is due, after it recorded the
decisions. Your readers must trust this key too, for verdicts only.

## Read the journal

The workflow keeps the journal on the branch `uske-journal` of your repository. Set `journal-branch`
to use another name. The workflow clones it outside your checkout, so your repository may hold a `results/` directory of its own. You do not create it: the first run creates the branch as an orphan, with no shared history. Each
step then adds a commit, and the workflow pushes it before the next placement.

The branch is append-only, so do not protect it in a way that blocks the workflow: no required pull
request, no required status checks. Let `github-actions` push to it.

If two first runs start together, both try to create the branch. The one that loses takes the
branch the other created and goes on.

## Open issues for the owners

The screening opens no issue on its own. To get one issue per owner and policy, listing what is blocked
for them, call `extra-notify.yml` after it, and grant it `issues: write`:

```yaml
  notify:
    needs: screen
    if: always()
    permissions:
      contents: read
      issues: write
    uses: SNCFdevelopers/uske/.github/workflows/extra-notify.yml@v0.16
    with:
      journal-branch: uske-journal   # the same as the screening's
```

What only the operators can fix, such as a judge that failed twice in a row, gets an issue of
its own per policy. Without `config`, every issue goes to your repository. To send each owner's issues to its own
repository:

1. Commit an [adapter configuration](../reference/notify.md#uske-adapt-github).
2. Pass its path as `config`.
3. Pass a token that can write issues there as the secret `issues-token`.

`GITHUB_TOKEN` reaches your repository only.

The job reads the whole journal each time; an issue already up to date is not touched.

## Know what success looks like

The job succeeds when the screening ran, whatever it decided. An image that is rejected or
inconclusive is a business outcome, not a failure. The job fails only on a technical failure, such
as a registry that is unreachable or a push that is refused.

To read the outcome, open the journal on its branch. Each line has a `state` and often a `reason`
(see [journal states and reasons](../reference/reasons.md)).

## Read the results and reports

Each journal line for a verdict or a placement has a `run` field, the URL of the run that wrote it.
A line's report sits on the journal branch, at the path the line cites, relative to the root of
the branch: `reports/<policy name>/<digest>/<epoch>.md`. It was committed with the line, so it lives
as long as the line does. To read it:

```bash
git fetch origin uske-journal
git show "origin/uske-journal:reports/<policy name>/<digest>/<epoch>.md"
```

The run also attaches a copy of the reports it wrote, the artifact `uske-reports-<policy name>`,
which holds `reports.tar`. It lives for `report-retention-days` days, at most 90 on a public
repository, and re-running the job deletes the copy of the attempt before it. The branch keeps the
reports either way: you can re-run a failed job.

A report on the branch is never rewritten, and it stays in the branch history. `regis` keeps only
the redacted form of a secret it finds. A public repository publishes its reports with its journal
(see [journal states and reasons](../reference/reasons.md) for what a line records).

## Avoid parallel runs on one policy

The workflow runs at most one screening per policy name. A second run waits for the first. GitHub
keeps one waiting run per group, so a third run cancels the second, and the newest wins. A cancelled
run that never started places nothing.

## Pin a version

Reference the workflow by the moving tag of the `uske` release you want, as the
[reference](../reference/screen-workflow.md#tags) describes. The examples in this guide use `@v0.16`.
While `uske` is in 0.x, a minor version can break callers, so move to the next tag on purpose. The
tag also selects the versions of `regis`, `knock` and BuildKit that the run uses: you cannot
override them.

## Run on a self-hosted runner

The workflow is tested on GitHub-hosted runners only. A self-hosted runner differs in these ways:

- **Docker.** The runner needs Docker, because the judge, the placer and BuildKit run as containers.
- **BuildKit.** The workflow starts BuildKit as a privileged container. On a shared runner, replace
  it with rootless BuildKit.
- **Other registries.** The workflow logs in to `ghcr.io` only. An internal registry, such as a
  Harbor, is not supported yet, even if the runner can reach it.
- **Keyless signing.** It needs the runner to reach Fulcio and Rekor. If it cannot, sign with a key.
