#!/usr/bin/env bash
# What a cluster starts, and what it refuses for want of proof: knock's Kyverno policy, on images
# this script places, judges again and hands to real Pods. Exits 1 if one case changes.
#
#   deploy/kind/up.sh kyverno        # installs Kyverno, then runs this
#   deploy/kind/kyverno/check.sh     # again, on the same cluster
#
# The policy is knock's own example (`mise run contracts` refreshes the copy). Only the registry,
# the keys and the namespace it covers are set here. Three namespaces, three readers:
#   gate             trusts the admission key, and the key of the re-judgments for verdicts
#   gate-one-key     trusts the admission key only
#   gate-one-key-old the same, once the verdict of the admission is too old
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
NS=uske
REGISTRY="registry.$NS.svc.cluster.local:5000"
RUN="kyverno-$(date +%s)"  # a project of its own: what an earlier run signed stays there
kubectl config use-context kind-uske >/dev/null

pinned() { sed -n "s|.*{name: $1, newName: \([^,]*\), digest: \"\(sha256:[0-9a-f]\{64\}\)\"}.*|\1@\2|p" "$HERE/../kustomization.yaml"; }
OTHER="$(pinned knock)"  # an image of another registry, which the node already holds

run() {  # run <place|rejudge>: that Pod, to its end
  local pod="kyverno-$1" phase=""
  kubectl -n "$NS" delete pod "$pod" --ignore-not-found --now >/dev/null 2>&1
  sed "s|image: REGIS$|image: $(pinned regis)|; s|image: KNOCK$|image: $(pinned knock)|; s|RUN_ID|$RUN|" "$HERE/$1.yaml" \
    | kubectl -n "$NS" create -f - >/dev/null
  for _ in $(seq 120); do
    phase="$(kubectl -n "$NS" get pod "$pod" -o jsonpath='{.status.phase}')"
    case "$phase" in Succeeded) return ;; Failed) break ;; esac
    sleep 1
  done
  kubectl -n "$NS" logs "$pod" --all-containers >&2 || true
  echo "$pod did not succeed (${phase:-timed out})" >&2
  exit 1
}

key() { kubectl -n "$NS" get secret "$1" -o jsonpath='{.data.cosign\.pub}' | base64 -d; }
policy() {  # policy <namespace> [jq filter]: knock's example, for that namespace
  kubectl create namespace "$1" --dry-run=client -o yaml | kubectl apply -f - >/dev/null
  kubectl -n "$1" delete pods --all --now >/dev/null 2>&1
  kubectl delete imagevalidatingpolicy "$1" --ignore-not-found >/dev/null
  kubectl create --dry-run=client -o json -f "$HERE/require-fresh-knock-verdict.yaml" \
    | jq --arg ns "$1" --arg glob "$REGISTRY/*" --arg admission "$(key uske-knock-key)" \
      --arg orchestrator "$(key uske-verdict-key)" '
        .metadata.name = $ns
        | .spec.matchConstraints.namespaceSelector.matchLabels = {"kubernetes.io/metadata.name": $ns}
        | .spec.matchImageReferences = [{glob: $glob}]
        | (.spec.attestors[] | select(.name == "admission")).cosign.key.data = $admission
        | (.spec.attestors[] | select(.name == "orchestrator")).cosign.key.data = $orchestrator
        | '"${2:-.}" \
    | kubectl create -f - >/dev/null
  kubectl wait imagevalidatingpolicy "$1" --for=jsonpath='{.status.conditionStatus.ready}'=true --timeout=60s >/dev/null
  # Ready comes a moment before the API server calls the webhook.
  for _ in $(seq 30); do
    pod "$1" "{containers: [{name: \"c\", image: \"$UNSIGNED\"}]}" --dry-run=server >/dev/null 2>&1 || return 0
    sleep 1
  done
  echo "the policy $1 refuses nothing" >&2
  exit 1
}

failures=0
report() {  # report <ok|KO> <namespace> <case> [what was seen instead]
  printf '%-3s %-17s %s\n' "$1" "$2" "$3"
  [[ "$1" == ok ]] || { failures=$((failures + 1)); printf '      %s\n' "$4"; }
}
pod() {  # pod <namespace> <spec, as jq> [kubectl flags]: creates it, prints its name
  local ns="$1" spec="$2"
  shift 2
  jq -n "{apiVersion: \"v1\", kind: \"Pod\", metadata: {generateName: \"case-\"}, spec: $spec}" \
    | kubectl -n "$ns" create -o name "$@" -f - 2>&1
}
one() { echo "{containers: [{name: \"c\", image: \"$1\"}]}"; }
with_init() { echo "{initContainers: [{name: \"i\", image: \"$1\"}], containers: [{name: \"c\", image: \"$2\"}]}"; }
starts() {  # starts <namespace> <case> <spec>: the Pod runs, on the node
  local seen
  if seen="$(pod "$1" "$3")" && kubectl -n "$1" wait "$seen" --for=condition=Ready --timeout=60s >/dev/null 2>&1; then
    report ok "$1" "starts:  $2"
  else
    report KO "$1" "starts:  $2" "$seen"
  fi
}
accepted() {  # accepted <namespace> <case> <spec>: the cluster takes the Pod, which is not run
  local seen
  if seen="$(pod "$1" "$3" --dry-run=server)"; then report ok "$1" "starts:  $2"; else report KO "$1" "starts:  $2" "$seen"; fi
}
refusal() {  # refusal <namespace> <case> <proof the message names> <exit code> <output>
  if [[ "$4" != 0 && "$5" == *"$3"* ]]; then report ok "$1" "refused: $2 ($3)"; else report KO "$1" "refused: $2 ($3)" "$5"; fi
}
refused() {  # refused <namespace> <case> <proof the message names> <spec>
  local seen code=0
  seen="$(pod "$1" "$4" --dry-run=server)" || code=$?
  refusal "$1" "$2" "$3" "$code" "$seen"
}

UNSIGNED="$REGISTRY/mirror/pause:3.10"
ADMITTED="$REGISTRY/$RUN/admitted:3.10"
REFUSED_LATER="$REGISTRY/$RUN/refused-later:3.10"
BY_EXCEPTION="$REGISTRY/$RUN/by-exception:3.10"
VERDICT_ONLY="$REGISTRY/$RUN/verdict-only:3.10"
RENAMED="$REGISTRY/$RUN/renamed:3.10"
# What each refusal must say.
NOT_ADMITTED="an image carries no signature of the admission key"
NOT_PASSED="the last verdict signed on an image is not PASSED"
OTHER_NAME="the last verdict signed on an image names another repository"
TOO_OLD="an image was analyzed more than 30 days ago"

run place
ONE_KEY='(.spec.variables[] | select(.name == "signed")).expression |= sub(", attestors.orchestrator"; "")'
policy gate
policy gate-one-key "$ONE_KEY"
# 30 days go by: the same policy, with a tolerance of one second.
policy gate-one-key-old "$ONE_KEY | .spec.validations[].expression |= sub(\"720h\"; \"1s\")"

starts gate "an admitted image" "$(one "$ADMITTED")"
starts gate "an admitted image, before its re-judgment" "$(one "$REFUSED_LATER")"
running="$(kubectl -n gate get pods -o json | jq -r --arg image "$REFUSED_LATER" '.items[] | select(.spec.containers[0].image | startswith($image)) | .metadata.name')"
run rejudge  # the hardened playbook: FAILED on refused-later, by the key of the re-judgments

refused gate "an unsigned image" "$NOT_ADMITTED" "$(one "$UNSIGNED")"
refused gate "an image placed by exception" "$NOT_ADMITTED" "$(one "$BY_EXCEPTION")"
refused gate "a PASSED, no admission signature" "$NOT_ADMITTED" "$(one "$VERDICT_ONLY")"
refused gate "an image whose last verdict is FAILED" "$NOT_PASSED" "$(one "$REFUSED_LATER")"
refused gate "an admitted image copied under another name" "$OTHER_NAME" "$(one "$RENAMED")"

accepted gate "an admitted image in an init container" "$(with_init "$ADMITTED" "$OTHER")"
refused gate "an unsigned image in an init container" "$NOT_ADMITTED" "$(with_init "$UNSIGNED" "$ADMITTED")"
code=0
seen="$(kubectl -n gate debug "$running" --image="$UNSIGNED" --profile=general 2>&1)" || code=$?
refusal gate "an unsigned image in kubectl debug" "$NOT_ADMITTED" "$code" "$seen"

# The Pod started before the FAILED keeps running, and can still be changed and cleaned up.
if seen="$(kubectl -n gate label pod "$running" bench=kept 2>&1)" \
  && kubectl -n gate wait pod "$running" --for=condition=Ready --timeout=5s >/dev/null 2>&1; then
  report ok gate "keeps running: the Pod started before the FAILED"
else
  report KO gate "keeps running: the Pod started before the FAILED" "$seen"
fi
accepted gate "an image of another registry: the policy does not look at it" "$(one "$OTHER")"

# A reader that does not know the key of the re-judgments misses the FAILED.
starts gate-one-key "the image whose last verdict is FAILED: it reads the older PASSED" "$(one "$REFUSED_LATER")"
refused gate-one-key-old "the same image, once that PASSED is too old" "$TOO_OLD" "$(one "$REFUSED_LATER")"

kubectl delete pods --all --now -n gate >/dev/null
kubectl delete pods --all --now -n gate-one-key >/dev/null
[[ "$failures" == 0 ]] || { echo "$failures case(s) changed" >&2; exit 1; }
echo "Every case is as expected."
