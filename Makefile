# Contract shared by regis, knock and uske: CI calls only these targets.
.PHONY: ci-tools lint test security image smoke settings

CI_IMAGE ?= uske:ci
ARGO ?= $(shell command -v argo || echo .bin/argo)

ci-tools: ## Installs argo in .bin/ (version and checksum pinned)
	mkdir -p .bin
	curl -sfL -o .bin/argo.gz https://github.com/argoproj/argo-workflows/releases/download/v4.1.4/argo-linux-amd64.gz
	echo "2c8ef41d53593f2ee64d85fb69b631c89a0fc2c57e6ce011422caa525a97ec58  .bin/argo.gz" | sha256sum -c -
	gunzip -f .bin/argo.gz && chmod +x .bin/argo

lint: ## ruff, then the manifests rendered by kustomize, validated by argo and checked by their test
	uv run ruff check .
	uv run ruff format --check .
	@d="$$(mktemp -d)" && trap 'rm -rf "$$d"' EXIT && \
	kubectl kustomize deploy/kind > "$$d/uske.yaml" && $(ARGO) lint --offline "$$d/uske.yaml"
	uv run python -m pytest --no-cov -q tests/test_manifests.py

test: ## Tests and branch coverage (90 %)
	uv run python -m pytest

security: ## pip-audit, blocking from HIGH up (same command in the three repositories)
	@d="$$(mktemp -d)" && trap 'rm -rf "$$d"' EXIT && \
	uv export -q --locked --all-extras --no-dev --no-emit-project --no-hashes -o "$$d/req.txt" && \
	{ uvx pip-audit==2.10.1 -r "$$d/req.txt" --no-deps --disable-pip --progress-spinner off --format=json --output "$$d/audit.json" || true; } && \
	test -s "$$d/audit.json" && \
	python3 .github/pip-audit-gate.py "$$d/audit.json" --min-severity HIGH

image: ## Builds the image and tests it
	docker build -t $(CI_IMAGE) .
	$(MAKE) smoke CI_IMAGE=$(CI_IMAGE)

smoke: ## Checks that an image starts: make smoke CI_IMAGE=<ref>
	docker run --rm $(CI_IMAGE) --help

settings: ## Applies .github/settings.json to the repository
	.github/apply-settings.sh
