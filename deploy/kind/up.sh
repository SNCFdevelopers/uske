#!/usr/bin/env bash
# Local environment for the uske: kind + Argo Workflows + an S3 gateway for its artifacts + a plain
# registry for Harbor, the published regis and knock. Then one screening, started by hand.
#
#   mise run bench:up       # deploy/kind/up.sh
#   mise run bench:dt       # deploy/kind/up.sh dt: then Dependency-Track, on that cluster
#   mise run bench:repair   # deploy/kind/up.sh repair: then the rebuild path, buildkitd and two sources to repair
#   mise run bench:harbor   # deploy/kind/up.sh harbor: then a Harbor filled from Zot, for `uske census`
#   mise run bench:kyverno  # deploy/kind/up.sh kyverno: then Kyverno, and the images it refuses
#   mise run bench:down     # deploy/kind/up.sh down
#
# kind, kubectl, helm and jq come from mise.toml (`mise install --locked`); Docker, curl and
# openssl from the machine.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
HERE="$ROOT/deploy/kind"
CLUSTER=uske
NS=uske
# regis and knock: the digests kustomization.yaml pins, the one place that holds them.
pinned() {
  local ref
  ref="$(sed -n "s|.*{name: $1, newName: \([^,]*\), digest: \"\(sha256:[0-9a-f]\{64\}\)\"}.*|\1@\2|p" "$HERE/kustomization.yaml")"
  [[ -n "$ref" ]] || { echo "no digest for $1 in $HERE/kustomization.yaml" >&2; exit 1; }
  echo "$ref"
}
KNOCK="$(pinned knock)"
REGIS="$(pinned regis)"
# Helm charts. Argo Workflows: its appVersion matches the argo CLI mise.toml pins (Renovate moves
# both, local ADR 0031).
# renovate: datasource=helm registryUrl=https://argoproj.github.io/argo-helm depName=argo-workflows
ARGO_WORKFLOWS_CHART=2.0.11
# renovate: datasource=helm registryUrl=https://dependencytrack.github.io/helm-charts depName=dependency-track
DEPENDENCY_TRACK_CHART=2.4.0
# renovate: datasource=helm registryUrl=https://helm.goharbor.io depName=harbor
HARBOR_CHART=1.20.0  # Harbor 2.16.0
# renovate: datasource=helm registryUrl=https://kyverno.github.io/kyverno depName=kyverno
KYVERNO_CHART=3.10.0  # Kyverno 1.20.0: knock's policy needs 1.20 or later
REGISTRY="registry.$NS.svc.cluster.local:5000"

CRANE="gcr.io/go-containerregistry/crane/debug@sha256:94f61956845714bea3b788445454ae4827f49a90dcd9dac28255c4cccb6220ad"  # v0.20.3

# Copy "source destination" pairs into the bench registry, whole index by digest, once.
mirror() {
  local script='while read -r src dst; do
  [ -n "$src" ] || continue
  if crane digest "$REGISTRY/$dst" >/dev/null 2>&1; then echo "present $dst"; else crane copy "$src" "$REGISTRY/$dst" && echo "copied $dst"; fi
done'
  kubectl -n "$NS" delete pod mirror --ignore-not-found >/dev/null
  kubectl -n "$NS" run mirror --rm -i --restart=Never --image="$CRANE" --overrides="$(jq -n \
    --arg image "$CRANE" --arg script "$script" --arg mirrors "$1" --arg registry "$REGISTRY" '{spec: {
    containers: [{name: "m", image: $image, command: ["sh", "-c", ($script + " <<EOF\n" + $mirrors + "\nEOF")],
      env: [{name: "REGISTRY", value: $registry}, {name: "SSL_CERT_FILE", value: "/ca/bundle.pem"}],
      volumeMounts: [{name: "ca", mountPath: "/ca"}]}],
    volumes: [{name: "ca", secret: {secretName: "registry-ca"}}]}}')"
}

# Load local images into the node.
# ponytail: through an archive; `kind load docker-image` fails on Docker Desktop's containerd
# store for multi-platform images. Zot, regis and knock (published, public on ghcr.io) are pulled
# by the node.
load() {
  local archive image
  archive="$(mktemp)"
  for image in "$@"; do
    docker save -o "$archive" "$image"
    kind load image-archive --name "$CLUSTER" "$archive"
  done
  rm -f "$archive"
}

# Push "repository:tag=local image" pairs to the bench registry, from the node, which already holds
# the images and reaches the service IP (the Docker Desktop daemon lives in a VM and cannot see a
# host port-forward).
push() {
  local node="$CLUSTER-control-plane" ip platform pair
  ip="$(kubectl -n "$NS" get svc registry -o jsonpath='{.spec.clusterIP}')"
  platform="linux/$(docker exec "$node" uname -m | sed 's/aarch64/arm64/;s/x86_64/amd64/')"  # only this one is on the node
  for pair in "$@"; do
    docker exec "$node" ctr -n k8s.io images tag --force "docker.io/library/${pair#*=}" "$ip:5000/${pair%%=*}" >/dev/null
    docker exec "$node" ctr -n k8s.io images push --local --skip-verify --platform "$platform" "$ip:5000/${pair%%=*}" >/dev/null
  done
}

if [[ "${1:-}" == "down" ]]; then
  kind delete cluster --name "$CLUSTER"
  exit 0
fi

# The rebuild path, on a cluster `up.sh` has built (change issue-transformation). Apart from the
# default bench on purpose: one pass of it holds tens of gigabytes of layers in the node. It adds
# buildkitd, which knock drives to rebuild, and two sources the `repair-demo` playbook sends to
# repair: one comes out repaired and is promoted, the other is refused and its source closed.
if [[ "${1:-}" == "repair" ]]; then
  kubectl config use-context "kind-$CLUSTER" >/dev/null
  kubectl -n "$NS" apply -f "$HERE/buildkitd.yaml"
  kubectl -n "$NS" rollout status deploy/buildkitd --timeout=180s
  mirror "
docker.io/library/alpine@sha256:02bb6f428431fbc2809c5d1b41eab5a68350194fb508869a33cb1af4444c9b11 mirror/alpine:3.18.0"
  docker build -q --provenance=false -t candidate-npm:dev "$HERE/candidate-npm"
  load candidate-npm:dev
  push producer/npm:1.0=candidate-npm:dev
  echo "Rebuild path ready. Screen the two sources to repair:"
  echo "  kubectl -n $NS create -f $HERE/repair.yaml && kubectl -n $NS get wf -w"
  exit 0
fi

# Dependency-Track, on a cluster `up.sh` has built: it watches, after admission, the SBOM knock
# signed, which dt-sync feeds it. Throwaway: no volume, and a fixed admin password, reachable only
# through a port-forward. Vulnerability data: OSV for Go only, which the 2.0 candidate needs.
if [[ "${1:-}" == "dt" ]]; then
  DT=dependency-track
  DT_PASSWORD=uske
  kubectl config use-context "kind-$CLUSTER" >/dev/null
  kubectl create namespace "$DT" --dry-run=client -o yaml | kubectl apply -f -
  # Created once: a new KEK would make the secrets already encrypted in PostgreSQL unreadable.
  kubectl -n "$DT" get secret dt-db >/dev/null 2>&1 || kubectl -n "$DT" create secret generic dt-db \
    --from-literal=username=dtrack --from-literal=password="$(openssl rand -hex 16)"
  kubectl -n "$DT" get secret dt-kek >/dev/null 2>&1 || kubectl -n "$DT" create secret generic dt-kek \
    --from-literal=kek="$(openssl rand -base64 32)"
  kubectl -n "$DT" apply -f "$HERE/dependency-track.yaml"
  kubectl -n "$DT" rollout status deploy/postgresql --timeout=180s
  helm repo add dependency-track https://dependencytrack.github.io/helm-charts >/dev/null 2>&1 || true
  helm upgrade --install dependency-track dependency-track/dependency-track --version "$DEPENDENCY_TRACK_CHART" \
    --namespace "$DT" --wait --timeout 15m \
    --set database.existingSecret.name=dt-db \
    --set secretManagement.database.kek.existingSecret.name=dt-kek \
    --set fileStorage.local.size=1Gi \
    --set frontend.apiBaseUrl=http://localhost:8083  # the UI is a static app: the browser calls the API

  # Configuration through the API, on a port of its own (8083 is the dt-api preview's).
  kubectl -n "$DT" port-forward svc/dependency-track-api-server 18083:8080 >/dev/null 2>&1 &
  forward=$!
  trap 'kill $forward' EXIT
  api=http://localhost:18083/api
  until curl -fsS "$api/version" >/dev/null 2>&1; do sleep 2; done
  # Only accepted while admin/admin is still the forced first password.
  curl -sS -o /dev/null -X POST "$api/v1/user/forceChangePassword" -d username=admin -d password=admin \
    -d newPassword="$DT_PASSWORD" -d confirmPassword="$DT_PASSWORD"
  auth="Authorization: Bearer $(curl -fsS -X POST "$api/v1/user/login" -d username=admin -d password="$DT_PASSWORD")"
  sources="$api/v2/extension-points/vuln-data-source/extensions"
  # NVD, on by default, mirrors the whole CVE catalogue for hours.
  curl -fsS -X PUT -H "$auth" -H 'Content-Type: application/json' "$sources/nvd/config" \
    -d '{"config": {"enabled": false, "cveFeedsUrl": "https://nvd.nist.gov/feeds"}}'
  curl -fsS -X PUT -H "$auth" -H 'Content-Type: application/json' "$sources/osv/config" \
    -d '{"config": {"enabled": true, "dataUrl": "https://storage.googleapis.com/osv-vulnerabilities",
         "ecosystems": ["Go"], "aliasSyncEnabled": false, "incrementalMirroringEnabled": true}}'
  latest() { curl -sS -H "$auth" "$api/v2/vuln-data-sources/osv/mirror-runs/latest" | jq -r '.status // "NONE"'; }
  if [[ "$(latest)" != COMPLETED ]]; then
    [[ "$(latest)" == RUNNING ]] || curl -fsS -X POST -H "$auth" "$api/v2/vuln-data-sources/osv/mirror-runs" >/dev/null
    until [[ "$(latest)" == COMPLETED ]]; do
      [[ "$(latest)" != FAILED ]] || { echo "OSV mirror failed" >&2; exit 1; }
      sleep 5
    done
  fi
  # dt-sync's access: a team with bounded permissions (change dt-sync, decision 9), its API key in
  # the uske's namespace. Created once: a new key per run would pile up in the team.
  team="$(curl -fsS -H "$auth" "$api/v1/team" | jq -r '.[] | select(.name == "dt-sync") | .uuid')"
  [[ -n "$team" ]] || team="$(curl -fsS -X PUT -H "$auth" -H 'Content-Type: application/json' \
    "$api/v1/team" -d '{"name": "dt-sync"}' | jq -r .uuid)"
  for permission in BOM_UPLOAD PROJECT_CREATION_UPLOAD VIEW_PORTFOLIO \
      PORTFOLIO_MANAGEMENT_READ PORTFOLIO_MANAGEMENT_CREATE PORTFOLIO_MANAGEMENT_UPDATE; do
    curl -sS -o /dev/null -X POST -H "$auth" "$api/v1/permission/$permission/team/$team"  # 304 if held
  done
  if ! kubectl -n "$NS" get secret uske-dt >/dev/null 2>&1; then
    key="$(curl -fsS -X PUT -H "$auth" "$api/v1/team/$team/key" | jq -r .key)"
    kubectl -n "$NS" create secret generic uske-dt --from-literal=DT_API_KEY="$key" \
      --from-literal=DT_URL="http://dependency-track-api-server.$DT.svc.cluster.local:8080"
  fi
  echo "Dependency-Track ready (admin / $DT_PASSWORD), OSV Go mirrored. Feed it the placed images:"
  echo "  kubectl -n $NS create -f $HERE/sync.yaml && kubectl -n $NS get wf -w"
  echo "API: kubectl -n $DT port-forward svc/dependency-track-api-server 8083:8080"
  echo "UI:  kubectl -n $DT port-forward svc/dependency-track-frontend 8084:8080  → http://localhost:8084"
  exit 0
fi

# Harbor, on a cluster `up.sh` has built and a screening has filled: `uske census` reads Harbor's
# own API (v2.0), which Zot does not speak (issue #116). Zot stays the registry the screenings
# place into; Harbor gets a copy of it, tag by tag, by digest, so knock's stamp travels inside each
# manifest. Every project is private, as in the house: the census must see what an anonymous
# reader cannot. Throwaway: no volume, a fixed admin password, plain HTTP inside the cluster, and
# a census robot that lists every project (system level, all projects, list rights only).
if [[ "${1:-}" == "harbor" ]]; then
  HB=harbor
  HB_PASSWORD=Harbor12345
  HB_HOST="harbor.$HB.svc.cluster.local"
  kubectl config use-context "kind-$CLUSTER" >/dev/null
  # --repo: `helm repo add` keeps an index the machine already holds, which may predate the pin.
  helm upgrade --install harbor harbor --repo https://helm.goharbor.io --version "$HARBOR_CHART" \
    --namespace "$HB" --create-namespace --wait --timeout 15m \
    --set expose.type=clusterIP --set expose.clusterIP.name=harbor --set expose.tls.enabled=false \
    --set externalURL="http://$HB_HOST" \
    --set persistence.enabled=false --set trivy.enabled=false \
    --set harborAdminPassword="$HB_PASSWORD"

  # What Zot holds, read through a port of its own (8082 is the registry UI's).
  kubectl -n "$NS" port-forward svc/registry 15000:5000 >/dev/null 2>&1 &
  zot_forward=$!
  kubectl -n "$HB" port-forward svc/harbor 18085:80 >/dev/null 2>&1 &
  hb_forward=$!
  trap 'kill $zot_forward $hb_forward' EXIT
  ca="$(mktemp)"
  kubectl -n "$NS" get secret registry-ca -o jsonpath='{.data.bundle\.pem}' | base64 -d > "$ca"
  zot() { curl -fsS --cacert "$ca" --resolve "registry:15000:127.0.0.1" "https://registry:15000$1"; }
  api=http://localhost:18085/api/v2.0
  until zot /v2/ >/dev/null 2>&1 && curl -fsS "$api/ping" >/dev/null 2>&1; do sleep 2; done
  repositories="$(zot /v2/_catalog | jq -r '.repositories[]')"
  [[ -n "$repositories" ]] || { echo "Zot holds nothing: run up.sh, then a screening, first" >&2; exit 1; }

  # Harbor pushes nothing into a project that does not exist: one per first path segment.
  for project in $(cut -d/ -f1 <<<"$repositories" | sort -u); do
    curl -sS -o /dev/null -u "admin:$HB_PASSWORD" -H 'Content-Type: application/json' -X POST \
      "$api/projects" -d "{\"project_name\": \"$project\", \"metadata\": {\"public\": \"false\"}}"  # 409 if present
  done
  # The census robot, created once: its secret is shown only at creation.
  if ! kubectl -n "$NS" get secret uske-census >/dev/null 2>&1; then
    robot="$(curl -fsS -u "admin:$HB_PASSWORD" -H 'Content-Type: application/json' -X POST "$api/robots" -d '{
      "name": "census", "level": "system", "duration": -1,
      "permissions": [{"kind": "project", "namespace": "*", "access": [
        {"resource": "repository", "action": "list"}, {"resource": "artifact", "action": "list"}]}]}')"
    kubectl -n "$NS" create secret generic uske-census --from-literal=HARBOR_URL="http://$HB_HOST" \
      --from-literal=HARBOR_USER="$(jq -r .name <<<"$robot")" \
      --from-literal=HARBOR_PASSWORD="$(jq -r .secret <<<"$robot")"
  fi

  # The copy, from inside the cluster. cosign's `sha256-….sig/.att` tags are left out: Harbor files
  # signatures as accessories of their image, not as images of their own.
  pairs="$(while read -r repository; do
    zot "/v2/$repository/tags/list" | jq -r --arg r "$repository" '.tags // [] | .[] | select(startswith("sha256-") | not) | "\($r):\(.)"'
  done <<<"$repositories")"
  script='crane auth login "$HARBOR" -u admin -p "$PASSWORD" >/dev/null
while read -r ref; do
  [ -n "$ref" ] || continue
  crane copy --insecure "$REGISTRY/$ref" "$HARBOR/$ref" >/dev/null && echo "copied $ref"
done'
  kubectl -n "$NS" delete pod harbor-fill --ignore-not-found >/dev/null
  kubectl -n "$NS" run harbor-fill --rm -i --restart=Never --image="$CRANE" --overrides="$(jq -n \
    --arg image "$CRANE" --arg script "$script" --arg refs "$pairs" --arg registry "$REGISTRY" \
    --arg harbor "$HB_HOST" --arg password "$HB_PASSWORD" '{spec: {
    containers: [{name: "f", image: $image, command: ["sh", "-c", ($script + " <<EOF\n" + $refs + "\nEOF")],
      env: [{name: "REGISTRY", value: $registry}, {name: "HARBOR", value: $harbor},
            {name: "PASSWORD", value: $password}, {name: "SSL_CERT_FILE", value: "/ca/bundle.pem"}],
      volumeMounts: [{name: "ca", mountPath: "/ca"}]}],
    volumes: [{name: "ca", secret: {secretName: "registry-ca"}}]}}')"
  rm -f "$ca"
  echo "Harbor ready (admin / $HB_PASSWORD), filled from Zot. Count the bypass:"
  echo "  kubectl -n $NS create -f $HERE/census.yaml && kubectl -n $NS get wf -w"
  echo "UI: kubectl -n $HB port-forward svc/harbor 8085:80  → http://localhost:8085"
  exit 0
fi

# Kyverno, on a cluster `up.sh` has built: knock's policy refuses a Pod whose image lacks a proof
# (issue #190). The admission controller alone: the others report and clean up. No screening is
# needed: check.sh places its own images, and exits 1 if a case changes.
if [[ "${1:-}" == "kyverno" ]]; then
  kubectl config use-context "kind-$CLUSTER" >/dev/null
  # The registry's CA, the last of the bundle: with all of it, helm's release outgrows a Secret.
  ca="$(mktemp)"
  kubectl -n "$NS" get secret registry-ca -o jsonpath='{.data.bundle\.pem}' | base64 -d \
    | awk '/BEGIN CERT/{c=""} {c=c $0 "\n"} END{printf "%s", c}' > "$ca"
  cd "$ROOT"  # from here, helm would take the directory kyverno/ for the chart
  helm upgrade --install kyverno kyverno --repo https://kyverno.github.io/kyverno --version "$KYVERNO_CHART" \
    --namespace kyverno --create-namespace --wait --timeout 10m \
    --set backgroundController.enabled=false --set cleanupController.enabled=false \
    --set reportsController.enabled=false --set-file global.caCertificates.data="$ca"
  # The node starts images of the bench registry: it needs its name and its CA.
  ip="$(kubectl -n "$NS" get svc registry -o jsonpath='{.spec.clusterIP}')"
  docker exec -i "$CLUSTER-control-plane" sh -ec '
    grep -q "^$1 $2\$" /etc/hosts || echo "$1 $2" >> /etc/hosts
    dir="/etc/containerd/certs.d/$2:5000"
    mkdir -p "$dir"
    cat > "$dir/ca.crt"
    printf "server = \"https://%s:5000\"\nca = \"ca.crt\"\n" "$2" > "$dir/hosts.toml"
  ' sh "$ip" "${REGISTRY%:*}" < "$ca"
  rm -f "$ca"
  exec "$HERE/kyverno/check.sh"
fi

# 1. Cluster, with this repository mounted on the node for the checkout step.
if ! kind get clusters | grep -qx "$CLUSTER"; then
  kind create cluster --name "$CLUSTER" --config - <<EOF
kind: Cluster
apiVersion: kind.x-k8s.io/v1alpha4
nodes:
  - role: control-plane
    extraMounts:
      - {hostPath: "$ROOT", containerPath: /repository, readOnly: true}
EOF
fi
kubectl config use-context "kind-$CLUSTER" >/dev/null
kubectl create namespace "$NS" --dry-run=client -o yaml | kubectl apply -f -

# 2. Argo Workflows, watching this namespace only.
helm repo add argo https://argoproj.github.io/argo-helm >/dev/null 2>&1 || true
helm upgrade --install argo-workflows argo/argo-workflows --version "$ARGO_WORKFLOWS_CHART" \
  --namespace "$NS" --wait \
  --set singleNamespace=true \
  --set "controller.workflowNamespaces={$NS}" \
  --set "server.authModes={server}"

# 3. Images, loaded into the node.
docker build -q --provenance=false -f "$ROOT/Dockerfile" -t uske:dev "$ROOT"
# A candidate with no package at all, built here: one file on scratch.
printf 'FROM scratch\nCOPY README.md /README.md\n' | docker build -q --provenance=false -t candidate-empty:dev -f - "$ROOT"
# A candidate with packages that passes regis: a Go binary on scratch (for Dependency-Track).
docker build -q --provenance=false -t candidate-go:dev "$HERE/candidate-go"
docker pull -q "$KNOCK" >/dev/null
load uske:dev candidate-empty:dev candidate-go:dev

# 4. TLS and secrets. A self-signed CA and Zot's certificate; a trust bundle (public CAs, which
# grype needs for its database, plus ours) handed to every tool through SSL_CERT_FILE; knock's
# test signing key; the registry roster.
if ! kubectl -n "$NS" get secret registry-tls >/dev/null 2>&1; then
  tls="$(mktemp -d)"
  # Full extensions: Python's ssl verifies strictly (key usage on the CA, key identifiers).
  openssl req -x509 -newkey rsa:2048 -nodes -days 30 -subj "/CN=uske kind CA" \
    -addext "basicConstraints=critical,CA:TRUE" -addext "keyUsage=critical,keyCertSign,cRLSign" \
    -keyout "$tls/ca.key" -out "$tls/ca.crt" 2>/dev/null
  openssl req -newkey rsa:2048 -nodes -subj "/CN=registry" -keyout "$tls/tls.key" -out "$tls/tls.csr" 2>/dev/null
  printf '%s\n' "subjectAltName=DNS:registry,DNS:registry.$NS.svc,DNS:${REGISTRY%:*}" \
    "keyUsage=critical,digitalSignature,keyEncipherment" "extendedKeyUsage=serverAuth" \
    "authorityKeyIdentifier=keyid" "subjectKeyIdentifier=hash" > "$tls/san"
  openssl x509 -req -in "$tls/tls.csr" -CA "$tls/ca.crt" -CAkey "$tls/ca.key" -CAcreateserial \
    -days 30 -extfile "$tls/san" -out "$tls/tls.crt" 2>/dev/null
  docker run --rm --entrypoint cat "$REGIS" /etc/ssl/certs/ca-certificates.crt > "$tls/bundle.pem"
  cat "$tls/ca.crt" >> "$tls/bundle.pem"
  kubectl -n "$NS" create secret tls registry-tls --cert="$tls/tls.crt" --key="$tls/tls.key"
  kubectl -n "$NS" create secret generic registry-ca --from-file=bundle.pem="$tls/bundle.pem"
  docker run --rm -u "$(id -u):$(id -g)" -e COSIGN_PASSWORD= -v "$tls:/keys" -w /keys --entrypoint cosign "$KNOCK" \
    generate-key-pair >/dev/null
  kubectl -n "$NS" create secret generic uske-knock-key \
    --from-file=cosign.key="$tls/cosign.key" --from-file=cosign.pub="$tls/cosign.pub"
  rm -rf "$tls"
fi
# The key that signs the re-judgments, apart: it cannot admit an image. Its own test, so that a
# bench created before it gets one.
if ! kubectl -n "$NS" get secret uske-verdict-key >/dev/null 2>&1; then
  keys="$(mktemp -d)"
  docker run --rm -u "$(id -u):$(id -g)" -e COSIGN_PASSWORD= -v "$keys:/keys" -w /keys \
    --entrypoint cosign "$KNOCK" generate-key-pair >/dev/null
  kubectl -n "$NS" create secret generic uske-verdict-key \
    --from-file=cosign.key="$keys/cosign.key" --from-file=cosign.pub="$keys/cosign.pub"
  rm -rf "$keys"
fi
# knock rebuilds for the node's architecture: syft and regis then read the image where they run.
# The apt mirror is plain HTTP: a Debian image without ca-certificates cannot verify HTTPS.
build_platform="linux/$(docker exec "$CLUSTER-control-plane" uname -m | sed 's/aarch64/arm64/;s/x86_64/amd64/')"
kubectl -n "$NS" create secret generic uske-knock \
  --from-literal=KNOCK_REGISTRIES="{\"local\": {\"host\": \"$REGISTRY\"}, \"transit\": {\"host\": \"$REGISTRY/transit\"}}" \
  --from-literal=KNOCK_TRANSFORM_PACKAGE_MIRRORS='{"bench": {"apt": "http://deb.debian.org", "apk": "https://dl-cdn.alpinelinux.org"}}' \
  --from-literal=KNOCK_BUILD_PLATFORM="$build_platform" \
  --from-literal=BUILDKIT_HOST=tcp://buildkitd:1234 \
  --from-literal=KNOCK_ATTEST_SIGNER=key --from-literal=KNOCK_ATTEST_KEY_REF=/keys/cosign.key \
  --from-literal=COSIGN_PASSWORD= --from-literal=SSL_CERT_FILE=/etc/registry-ca/bundle.pem \
  --from-literal=KNOCK_SBOM_FORMATS='["spdx-json","cyclonedx-json"]' \
  --dry-run=client -o yaml | kubectl apply -f -
# What replaces knock's signer on the step that signs the re-judgments (`knock-sign`).
kubectl -n "$NS" create secret generic uske-verdict-signer \
  --from-literal=KNOCK_ATTEST_SIGNER=key --from-literal=KNOCK_ATTEST_KEY_REF=/keys/verdict/cosign.key \
  --from-literal=COSIGN_PASSWORD= \
  --from-literal=KNOCK_ATTEST_ADMISSION_SIGNER='{"key": "/keys/admission/cosign.pub"}' \
  --dry-run=client -o yaml | kubectl apply -f -
# The artifact repository's credentials (artifacts.yaml): created once, never committed.
kubectl -n "$NS" get secret uske-artifacts >/dev/null 2>&1 || kubectl -n "$NS" create secret generic uske-artifacts \
  --from-literal=accesskey=uske --from-literal=secretkey="$(openssl rand -hex 16)"
# The journal's prefix (s3://uske/results, the same store): the artifact repository's keys, since
# RustFS grants no right by prefix. The address is no secret: a ConfigMap.
kubectl -n "$NS" create secret generic uske-journal \
  --from-literal=accesskey="$(kubectl -n "$NS" get secret uske-artifacts -o jsonpath='{.data.accesskey}' | base64 -d)" \
  --from-literal=secretkey="$(kubectl -n "$NS" get secret uske-artifacts -o jsonpath='{.data.secretkey}' | base64 -d)" \
  --dry-run=client -o yaml | kubectl apply -f -
kubectl -n "$NS" create configmap uske-journal \
  --from-literal=AWS_ENDPOINT_URL=http://artifacts:9000 --from-literal=AWS_DEFAULT_REGION=us-east-1 \
  --from-literal=USKE_INSTANCE=urn:uske:kind \
  --dry-run=client -o yaml | kubectl apply -f -
kubectl -n "$NS" create secret generic uske-harbor \
  --from-literal=HARBOR_HOST="$REGISTRY" --from-literal=SSL_CERT_FILE=/etc/registry-ca/bundle.pem \
  --dry-run=client -o yaml | kubectl apply -f -

# 5. uske, the registry (Zot, for the node's architecture) and an S3 gateway, the artifact repository a
#    screening's children pass their work through (with the configmap `artifact-repositories`,
#    as in Argo's quick-start). The transit where rebuilds are held is a prefix of that same
#    registry: it stands in for a private Harbor project, and Zot does not close it. Nothing is
#    rebuilt until `up.sh repair` adds buildkitd.
arch="$(docker exec "$CLUSTER-control-plane" uname -m | sed 's/aarch64/arm64/;s/x86_64/amd64/')"
kubectl kustomize "$HERE" | sed "s/zot-linux-arm64/zot-linux-$arch/" | kubectl apply -n "$NS" -f -
kubectl -n "$NS" rollout status deploy/registry --timeout=120s
kubectl -n "$NS" rollout status deploy/artifacts --timeout=120s
kubectl -n "$NS" rollout status deploy/otel-collector --timeout=180s
kubectl -n "$NS" rollout status deploy/prometheus --timeout=180s

# knock's public key becomes Zot's only trusted cosign key: a green badge then means "signed at
# admission by knock", nothing else (design, decision 13). The key of the re-judgments stays out.
kubectl -n "$NS" delete pod trust-key --ignore-not-found >/dev/null
kubectl -n "$NS" run trust-key --rm -i --restart=Never --image=uske:dev --overrides='{"spec":{
  "containers":[{"name":"t","image":"uske:dev","imagePullPolicy":"Never",
    "env":[{"name":"SSL_CERT_FILE","value":"/ca/bundle.pem"}],
    "command":["python","-c","import urllib.request as u; r=u.Request(\"https://registry:5000/v2/_zot/ext/cosign\", data=open(\"/key/cosign.pub\",\"rb\").read(), method=\"POST\"); print(\"trusted key uploaded:\", u.urlopen(r).status)"],
    "volumeMounts":[{"name":"ca","mountPath":"/ca"},{"name":"key","mountPath":"/key"}]}],
  "volumes":[{"name":"ca","secret":{"secretName":"registry-ca"}},{"name":"key","secret":{"secretName":"uske-knock-key"}}]}}'

# 6. Three producer tags in the registry, three real images: 1.1 is the
#    uske image (Alpine, busybox under GPL-2.0: what the licence rule sees, DEBT-13).
#    1.0 is a scratch image holding one file (no package). 2.0 is a Go binary on scratch whose
#    dependency has known advisories: placed (CVE rules only warn in redistribution), then
#    watched by Dependency-Track (`up.sh dt`).
push producer/app:1.0=candidate-empty:dev producer/app:1.1=uske:dev producer/app:2.0=candidate-go:dev
# No candidate list: each screening, knock's plan names what it would copy (D-30).

# 7. Known products for the demonstration policies (change politiques-de-demonstration): copied
#    once into Zot under mirror/, whole index by digest, so what regis judges here is byte for
#    byte what the 2026-09-19 spike judged. After this, no network is needed.
mirror "
docker.io/library/redis@sha256:520775a41a63e77e06c73e35d2fd9cc15921a609516818796b4ecbb813078bc7 mirror/redis:7.4-alpine
registry.k8s.io/coredns/coredns@sha256:40384aa1f5ea6bfdc77997d243aec73da05f27aed0c5e9d65bfa98933c519d97 mirror/coredns:v1.12.0
gcr.io/distroless/static-debian12@sha256:afa5c872c891853ca7fcf1f12c3edb23f7eeef36189728842dd51042ff57f7ab mirror/distroless-static:nonroot
docker.io/library/nginx@sha256:65645c7bb6a0661892a8b03b89d0743208a18dd2f3f17a54ef4b76fb8e2f2a10 mirror/nginx:1.27-alpine
ghcr.io/sigstore/cosign/cosign@sha256:6bbe0d281d955c79f85b325f0f7e651c1bcab5a4fa4ad4903d74955178a3b2eb mirror/cosign:v3.1.1
registry.k8s.io/pause@sha256:ee6521f290b2168b6e0935a181d4cff9be1ac3f505666ef0e3c98fae8199917a mirror/pause:3.10
docker.io/library/hello-world@sha256:5e23090353324d887c48ad5e5c56d294eab81588df9605b07d1afe895f9cc8f8 mirror/hello-world:latest"

# 8. The grype database, once, before any screening: a bench without it makes every full-regime
#    evaluation inconclusive. The CronWorkflow is suspended here; this Workflow, named, is the one waited for.
#    Argo creates the bucket only on a first write, and an optional input in a missing bucket is
#    an error, not "absent": create it first, from inside the store (200 when it already exists).
#    Versioned: the journal lives there too, and uske refuses to write to an unversioned bucket.
kubectl -n "$NS" exec deploy/artifacts -- sh -c 'curl -fsS -o /dev/null -X PUT --aws-sigv4 "aws:amz:us-east-1:s3" \
  --user "$RUSTFS_ACCESS_KEY:$RUSTFS_SECRET_KEY" http://localhost:9000/uske &&
  curl -fsS -o /dev/null -X PUT --aws-sigv4 "aws:amz:us-east-1:s3" \
  --user "$RUSTFS_ACCESS_KEY:$RUSTFS_SECRET_KEY" -H "Content-Type: application/xml" \
  --data "<VersioningConfiguration xmlns=\"http://s3.amazonaws.com/doc/2006-03-01/\"><Status>Enabled</Status></VersioningConfiguration>" \
  "http://localhost:9000/uske?versioning"'
wf="$(kubectl -n "$NS" create -f "$HERE/grype-db.yaml" -o name)"
# `kubectl wait` takes one condition: poll the phase, so a failed fill stops here at once.
phase=""
for _ in $(seq 90); do  # 90 x 10 s: 15 minutes
  phase="$(kubectl -n "$NS" get "$wf" -o jsonpath='{.status.phase}')"
  case "$phase" in Succeeded|Failed|Error) break ;; esac
  sleep 10
done
if [[ "$phase" != Succeeded ]]; then
  echo "The grype database fill ($wf) did not succeed (${phase:-timed out}). See: kubectl -n $NS get wf, argo -n $NS logs $wf" >&2
  exit 1
fi

echo "Ready. Start a screening: mise run bench:screen"
echo "Refill the grype database by hand after a long pause: kubectl -n $NS create -f $HERE/grype-db.yaml"
echo "Argo UI:     kubectl -n $NS port-forward svc/argo-workflows-server 2746:2746  → https://localhost:2746"
echo "Registry UI: kubectl -n $NS port-forward svc/registry 8082:5000               → https://localhost:8082"
echo "Alerts:      kubectl -n $NS port-forward svc/prometheus 9090:9090              → http://localhost:9090/alerts"
echo "What knock attached to a placed image, verified: $HERE/attestations.sh 2.0"
echo "Dependency-Track: mise run bench:dt, then a dt-sync pass: kubectl -n $NS create -f $HERE/sync.yaml"
echo "What a cluster refuses without proof: mise run bench:kyverno"
echo "Rebuild path: mise run bench:repair, then: kubectl -n $NS create -f $HERE/repair.yaml"
