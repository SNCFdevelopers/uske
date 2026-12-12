# AGENTS.md

Instructions for coding agents working on `uske`. This file is the single
source; there is no `CLAUDE.md`. The conventions this repository ruled on
are in the ontrack block below, generated from `docs/adr/` by
`npx ontrack apply`; never edit that block by hand.

## Where knowledge lives

- **Decisions**: ADRs under `docs/adr/` (the ruled conventions are summarised in the ontrack block below).
- **Architecture**: `docs/architecture/arc42.md`.
- **Changes**: OpenSpec, under `openspec/`.

## Commands

CI only calls these `Makefile` targets; the contract is the same in `regis`, `knock` and `uske`.

```bash
make test       # pytest with branch coverage, blocking under 90 %
make lint       # ruff, then the manifests rendered by kustomize and validated by argo lint
make security   # pip-audit, blocking from HIGH
make image      # builds the image and runs it once
```

`make lint` needs `kubectl` and `argo` on the `PATH`. `make ci-tools` installs `argo` into `.bin/`, but only on Linux amd64.

The `.github/` files listed in `.github/workflows/socle-drift.yml` are the common foundation: they are changed in `regis`, then copied here unchanged. A workflow specific to `uske` is named `extra-*.yml`.

## gstack (recommended)

This project uses [gstack](https://github.com/garrytan/gstack) for AI-assisted workflows.
Install it for the best experience:

```bash
git clone --depth 1 https://github.com/garrytan/gstack.git ~/.claude/skills/gstack
cd ~/.claude/skills/gstack && ./setup --team
```

Skills like /qa, /ship, /review, /investigate, and /browse become available after install.
Use /browse for all web browsing (Aside first, the bundled gstack browser as fallback). Use ~/.claude/skills/gstack/... for gstack file paths.

<!-- ontrack:begin -->
## Project instructions (ontrack)

When asked to review, rule on or supersede an ADR, run `npx -p @trivoallan/ontrack ontrack review [adr]` and follow its output. When asked to record a new decision, run `npx -p @trivoallan/ontrack ontrack decide` and follow its output. Before pushing, run `npx -p @trivoallan/ontrack ontrack check` and fix what it reports.

### Branching (local/SDR-0009-branching)

```yaml
branching:
  model: github-flow
  merge: squash
  prefixes: [feat, fix, docs, ci]
```

### Delivery (local/SDR-0011-delivery)

```yaml
deploy:
  environments: []
release:
  tool: release-please
```

### Socle commun à regis, knock et uske (local/SDR-0017-socle-commun)

```yaml
commits:
  scopes: []
  tool: commitlint
forge:
  host: github
ci:
  tool: github-actions
  gate: bloquante
```

### Record architecture decisions (ontrack-engineering/ADR-0001-record-architecture-decisions)

```yaml
record-architecture-decisions:
  format: nygard
```

### Localization (ontrack-engineering/ADR-0002-localization)

```yaml
localization:
  language:
    default: english
    documentation:
    commits:
    code:
    comments:
```

- Write documentation, commit messages, code and comments in the language the matching `localization.language` key rules (`localization.language.default` when that key is empty) from the first draft, and never write English first to translate it.

### Software architecture (ontrack-engineering/ADR-0003-architecture)

```yaml
architecture:
  pattern: hexagonal
```

### Languages (ontrack-engineering/ADR-0004-languages)

```yaml
languages:
  main:
    name: Python
```

### Validation (ontrack-engineering/ADR-0005-validation)

```yaml
validation:
  boundary: pydantic
  data_files: json-schema
```

### Tests (ontrack-engineering/ADR-0007-tests)

```yaml
tests:
  coverage_target: 90
```

### Documentation (ontrack-engineering/ADR-0008-documentation)

```yaml
docs:
  tool: none
  root: docs/
  audience: public
```

### Not yet decided

- Commits (ontrack-engineering/ADR-0006-commits)
- Branching (ontrack-engineering/ADR-0009-branching)
- Architecture documentation (ontrack-engineering/ADR-0010-architecture-documentation)
- Forge and continuous integration (ontrack-engineering/ADR-0011-forge-and-ci)
- Delivery (ontrack-engineering/ADR-0012-delivery)
- Frontend (ontrack-engineering/ADR-0013-frontend)
- Work tracking (ontrack-engineering/ADR-0014-work-tracking)
- Secrets (ontrack-engineering/ADR-0015-secrets)
- Changes (ontrack-engineering/ADR-0016-changes)
- Agent tooling (ontrack-engineering/ADR-0017-agent-tooling)
- Dependencies (ontrack-engineering/ADR-0018-dependencies)
- Vulnerabilities (ontrack-engineering/ADR-0019-vulnerabilities)
- Adding a dependency (ontrack-engineering/ADR-0020-adding-dependencies)
- Build provenance (ontrack-engineering/ADR-0021-build-provenance)
- Review and merge (ontrack-engineering/ADR-0022-review-and-merge)
- License (ontrack-engineering/ADR-0023-license)
- Code scanning (ontrack-engineering/ADR-0024-code-scanning)
- Tools outside the package manager (ontrack-engineering/ADR-0025-tools)
- Agent identity (ontrack-engineering/ADR-0026-agent-identity)
- Infrastructure (ontrack-engineering/ADR-0027-infrastructure)
- Writing (ontrack-engineering/ADR-0028-writing)

<!-- ontrack:end -->
