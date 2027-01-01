#!/usr/bin/env bash
# What knock attached to a placed image, verified before anything is shown: the image signature,
# its lineage (SLSA dependency/v1 for a copy, SLSA Provenance v1 for a rebuild: the source and its
# digest, the `digest` of the result line), the last verdict (SLSA VSA), the regis report it rests
# on, and each SBOM. Any verification failure prints nothing and exits 1.
#
# Two keys, each trusted for its own role: the admission's for everything, the re-judgments' for a
# verdict and its report only. An image signature by the second would not count.
#
#   deploy/kind/attestations.sh 2.0
#   COSIGN_PUB=other.pub deploy/kind/attestations.sh 2.0   # must fail
set -euo pipefail

TAG="${1:?usage: attestations.sh <tag of shared-test/app>}"
NS=uske
work="$(mktemp -d)"
# Zot through a port of its own (8082 is the zot-ui preview's). Its certificate names the
# service, not localhost: TLS is not checked here, the signatures are.
kubectl -n "$NS" port-forward svc/registry 18082:5000 >/dev/null 2>&1 &
forward=$!
trap 'kill $forward; rm -rf "$work"' EXIT
IMAGE="localhost:18082/shared-test/app:$TAG"
key="${COSIGN_PUB:-$work/cosign.pub}"
[[ -n "${COSIGN_PUB:-}" ]] || kubectl -n "$NS" get secret uske-knock-key \
  -o jsonpath='{.data.cosign\.pub}' | base64 -d > "$key"
verdict_key="$work/verdict.pub"
kubectl -n "$NS" get secret uske-verdict-key -o jsonpath='{.data.cosign\.pub}' | base64 -d > "$verdict_key"
until curl -sk -o /dev/null "https://localhost:18082/v2/"; do sleep 1; done

flags=(--new-bundle-format --insecure-ignore-tlog --allow-insecure-registry)
# `cosign verify` also accepts an image that only carries attestations: both are sigstore bundles.
# The claim type alone tells the image signature, as in knock's own check.
cosign verify --key "$key" "${flags[@]}" "$IMAGE" 2>/dev/null \
  | jq -es '[.[][] | select(.critical.type == "https://sigstore.dev/cosign/sign/v1")] | select(length > 0)' \
    > "$work/signature.json" \
  || { echo "$IMAGE: signature not verified with $key" >&2; exit 1; }
statements() {  # statements <key> <predicate type>: each statement that key signed, one per line
  cosign verify-attestation --key "$1" "${flags[@]}" --type "$2" "$IMAGE" 2>/dev/null \
    | jq -c '.payload | @base64d | fromjson' || true
}
verify() {  # verify <predicate type> <file>: the first statement of that type by the admission
  statements "$key" "$1" | head -1 > "$2" && [[ -s "$2" ]]
}
DEPENDENCY=https://slsa.dev/dependency/v1
PROVENANCE=https://slsa.dev/provenance/v1
REPORT=https://regis.dev/predicate/report/v1
VSA=https://slsa.dev/verification_summary/v1
# A copy carries dependency/v1, a rebuild a provenance: one of the two, never neither.
if verify "$DEPENDENCY" "$work/lineage.json"; then
  lineage=$DEPENDENCY
elif verify "$PROVENANCE" "$work/lineage.json"; then
  lineage=$PROVENANCE
else
  echo "$IMAGE: no lineage attestation verified with $key" >&2; exit 1
fi
# The last verdict signed holds, whichever of the two keys signed it (knock ADR 0075).
{ statements "$key" "$VSA" | jq -c '. + {by: "the admission"}'
  statements "$verdict_key" "$VSA" | jq -c '. + {by: "a re-judgment"}'
} | jq -s 'sort_by(.predicate.timestamp, .predicate.verificationResult == "FAILED") | last // empty' > "$work/vsa.json"
[[ -s "$work/vsa.json" ]] || { echo "$IMAGE: no verdict verified with either key" >&2; exit 1; }
# Its report: the one whose canonical JSON has the digest the verdict cites.
cited="$(jq -r --arg type "$REPORT" '.predicate.inputAttestations[] | select(.name == $type) | .digest.sha256' "$work/vsa.json")"
{ statements "$key" "$REPORT"; statements "$verdict_key" "$REPORT"; } | while read -r statement; do
  digest="$(jq -cjS .predicate <<<"$statement" | sha256sum | cut -d' ' -f1)"
  [[ "$digest" != "$cited" ]] || echo "$statement" > "$work/report.json"
done
[[ -s "$work/report.json" ]] || { echo "$IMAGE: the report of the last verdict is not verified with either key" >&2; exit 1; }
for pair in "spdxjson spdxjson" "cyclonedx cyclonedx"; do
  read -r name type <<<"$pair"
  verify "$type" "$work/$name.json" \
    || { echo "$IMAGE: $type attestation not verified with $key" >&2; exit 1; }
done

echo "Image     $(jq -r '.[0].critical.image["docker-manifest-digest"]' "$work/signature.json")  signed by knock ✓"
echo
echo "Lineage ($lineage) ✓"
if [[ $lineage == "$DEPENDENCY" ]]; then
  jq -r '.predicate | "  policy         \(.knock.policy)\n  source         \(.upstream.registry)/\(.upstream.name):\(.upstream.version)\n  source_digest  sha256:\(.upstream.digest.sha256)\n  transformed    false"' "$work/lineage.json"
else
  jq -r '.predicate.buildDefinition | (.resolvedDependencies[] | select(.name == "source")) as $s | "  policy         \(.externalParameters.policy)\n  source         \($s.uri)\n  source_digest  sha256:\($s.digest.sha256)\n  transformed    true"' "$work/lineage.json"
fi
echo
echo "Judged on ($REPORT) ✓"
jq -r '.predicate | "  digest         \(.request.digest // .request.tag)\n  tier           \(.playbooks[0].tier_id // "none")\n  conclusion     \(.playbooks[0].conclusion // "none")"' "$work/report.json"
echo
echo "Verdict ($VSA) ✓"
jq -r '. as $s | .predicate | "  result         \(.verificationResult)\n  signed by      \($s.by), \(.timestamp)\n  levels         \(.verifiedLevels | join(", "))\n  verified at    \(.timeVerified)"' "$work/vsa.json"
echo
echo "SBOM SPDX (https://spdx.dev/Document) ✓"
jq -r '.predicate.packages | "  \(length) packages", (.[] | "  - \(.name) \(.versionInfo // "")")' "$work/spdxjson.json"
echo
echo "SBOM CycloneDX (https://cyclonedx.org/bom) ✓"
jq -r '.predicate.components // [] | "  \(length) components", (.[] | "  - \(.purl // .name)")' "$work/cyclonedx.json"
