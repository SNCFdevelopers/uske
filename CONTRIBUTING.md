# Contributing

Contributions are welcome. By proposing one, you agree that it is published under the
Apache 2.0 license, as section 5 of the [LICENSE](LICENSE) states. No CLA or
`Signed-off-by` is required.

## Before opening a pull request

- Once per clone, install the pinned tools and enable the hooks: `mise trust && mise install --locked`,
  `npm ci`, then `git config core.hooksPath .githooks`. They scan staged changes for secrets and check
  commit messages.
- Run `mise run setup` once, then `mise run check` before pushing: it runs what the CI blocks on,
  `ontrack check` included.
- Title the pull request in [Conventional Commits](https://www.conventionalcommits.org/)
  format (`feat: …`, `fix: …`), in English. The title becomes the merged commit, and the
  version and the changelog are derived from it.
- Report vulnerabilities privately: see [SECURITY.md](SECURITY.md).

Conventions and architecture notes for this repository are in [AGENTS.md](AGENTS.md) and
[`docs/architecture/README.md`](docs/architecture/README.md).

## Test

```bash
mise run test       # pytest, branch coverage, fails under 90 %
mise run lint       # ruff, then the manifests rendered by kustomize and checked by argo lint
mise run security   # Grype on a syft SBOM, fails on a fixable critical
mise run build      # build the image and run it once
mise run check      # all of the above, plus audit, vale and ontrack check
```

The CI's build steps call these tasks and nothing else; it also installs the tools
with mise and runs three repository checks of its own: no tracked nanopm data, actions
pinned by SHA, and a self-test of the settings script. `mise run lint` needs `kubectl`
on the `PATH`; mise installs `argo`.

[`tests/fixtures/repo`](tests/fixtures/repo) is a frozen copy of a policy repository — playbooks, one
policy and its refusal journal — so the tests do not depend on a checkout next door.
