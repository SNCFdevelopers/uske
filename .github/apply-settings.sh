#!/usr/bin/env bash
# Applies .github/settings.json to the current repository.
set -euo pipefail

cfg="$(dirname "$0")/settings.json"

# True if every scalar value of $1 is found at the same path in $2.
# Extra keys in $2, which the API always adds, are ignored; lists must have the same length.
covers() {
  jq -en --argjson w "$1" --argjson h "$2" \
    '([$w | paths(scalars | true)] | all(. as $p | ($w | getpath($p)) == ($h | getpath($p))))
     and ([$w | paths(type == "array")] | all(. as $p | ($w | getpath($p) | length) == ($h | getpath($p) | length)))' >/dev/null
}

# Rules form a list: index them by type, to compare regardless of order.
# Add the set of rule types (otherwise an extra type would go unnoticed) and sort the unordered lists.
norm='.rule_types = (.rules | map(.type) | sort)
  | .bypass_actors |= ((. // []) | sort_by([.actor_type, .actor_id]))
  | .rules |= (map(if .type == "required_status_checks" then .parameters.required_status_checks |= sort_by(.context) else . end)
               | map({(.type): (.parameters // true)}) | add)'

# 0 if the resource exists, 1 if GitHub answers 404, abort on any other error.
exists() {
  local err
  err="$(gh api "$1" 2>&1 >/dev/null)" && return 0
  case "$err" in *"(HTTP 404)"*) return 1 ;; esac
  echo "error on $1: $err" >&2; exit 1
}

if [ "${1:-}" = --self-test ]; then
  ! covers '{"s":[1]}' '{"s":[1,2]}'                            || { echo "failed: an extra list item must be seen"; exit 1; }
  ! covers '{"e":[]}' '{"e":["x"]}'                             || { echo "failed: a filled empty list must be seen"; exit 1; }
  a='{"bypass_actors":[{"actor_id":5,"actor_type":"RepositoryRole"},{"actor_id":1,"actor_type":"Team"}],"rules":[{"type":"deletion"},{"type":"required_status_checks","parameters":{"required_status_checks":[{"context":"lint"},{"context":"test"}]}}]}'
  b='{"id":7,"bypass_actors":[{"actor_id":1,"actor_type":"Team"},{"actor_id":5,"actor_type":"RepositoryRole"}],"rules":[{"type":"required_status_checks","parameters":{"required_status_checks":[{"context":"test","integration_id":1},{"context":"lint","integration_id":1}]}},{"type":"deletion"}]}'
  c="$(jq -c '.rules += [{"type":"creation"}]' <<<"$b")"
  covers "$(jq -c "$norm" <<<"$a")" "$(jq -c "$norm" <<<"$b")"  || { echo "failed: the order of rules and checks must be ignored"; exit 1; }
  ! covers "$(jq -c "$norm" <<<"$a")" "$(jq -c "$norm" <<<"$c")" || { echo "failed: an extra rule type must be seen"; exit 1; }
  covers '{"a":1}' '{"a":1,"b":2}'                              || { echo "failed: an extra key must be ignored"; exit 1; }
  ! covers '{"a":1}' '{"a":2}'                                  || { echo "failed: a different value must be seen"; exit 1; }
  ! covers '{"r":{"deletion":true}}' '{"r":{}}'                 || { echo "failed: a missing rule must be seen"; exit 1; }
  covers '{"s":[{"c":"lint"}]}' '{"s":[{"c":"lint","i":15368}]}' || { echo "failed: an extra field in a list must be ignored"; exit 1; }
  ! covers '{"a":false}' '{"a":true}'                           || { echo "failed: an expected false must be seen"; exit 1; }
  jq -e '.repository and .ruleset.name' "$cfg" >/dev/null       || { echo "failed: settings.json is incomplete"; exit 1; }
  echo "self-test ok"
  exit 0
fi

repo="${GITHUB_REPOSITORY:-$(gh repo view --json nameWithOwner --jq .nameWithOwner)}"
changes=0
report() { if [ "$2" = same ]; then echo "= $1"; else echo "~ $1"; changes=$((changes + 1)); fi; }

# 1. The repository: merging, features, secret scanning, Dependabot security updates.
info="$(gh api "repos/$repo")"
jq -e .security_and_analysis <<<"$info" >/dev/null || { echo "Administration permission missing: no security_and_analysis in the response" >&2; exit 1; }
want="$(jq -c .repository "$cfg")"
if covers "$want" "$info"; then report repository same
else gh api -X PATCH "repos/$repo" --input - <<<"$want" >/dev/null; report repository changed; fi

# 2. Topics: order does not matter.
want="$(jq -c '{names: .topics}' "$cfg")"
if [ "$(jq -c '.names | sort' <<<"$want")" = "$(gh api "repos/$repo/topics" --jq '.names | sort')" ]; then report topics same
else gh api -X PUT "repos/$repo/topics" --input - <<<"$want" >/dev/null; report topics changed; fi

# 3. Dependabot alerts: GET answers 204 when they are on, 404 otherwise.
want="$(jq -r .vulnerability_alerts "$cfg")"
have=false; exists "repos/$repo/vulnerability-alerts" && have=true
if [ "$want" = "$have" ]; then report vulnerability_alerts same
else gh api -X "$([ "$want" = true ] && echo PUT || echo DELETE)" "repos/$repo/vulnerability-alerts" --silent; report vulnerability_alerts changed; fi

# 4. Private Vulnerability Reporting.
want="$(jq -r .private_vulnerability_reporting "$cfg")"
have="$(gh api "repos/$repo/private-vulnerability-reporting" --jq .enabled)"
if [ "$want" = "$have" ]; then report private_vulnerability_reporting same
else gh api -X "$([ "$want" = true ] && echo PUT || echo DELETE)" "repos/$repo/private-vulnerability-reporting" --silent; report private_vulnerability_reporting changed; fi

# 5. CodeQL default setup, off: the advanced setup in codeql.yml runs it (ADR-0024).
want="$(jq -r .code_scanning_default_setup "$cfg")"
if [ "$want" = "$(gh api "repos/$repo/code-scanning/default-setup" --jq .state)" ]; then report code_scanning_default_setup same
else gh api -X PATCH "repos/$repo/code-scanning/default-setup" -f state="$want" --silent; report code_scanning_default_setup changed; fi

# 6. Rulesets: settings.json describes one; every other ruleset of the repository (made by hand) is deleted.
# Create or update the one in settings.json FIRST: main is never unprotected.
want="$(jq -c .ruleset "$cfg")"
name="$(jq -r .name <<<"$want")"
list="$(gh api --paginate "repos/$repo/rulesets?includes_parents=false")"
id="$(jq -r --arg n "$name" 'first(.[] | select(.name == $n) | .id) // empty' <<<"$list")"
if [ -n "$id" ] && covers "$(jq -c "$norm" <<<"$want")" "$(gh api "repos/$repo/rulesets/$id" | jq -c "$norm")"; then report ruleset same
elif [ -n "$id" ]; then gh api -X PUT "repos/$repo/rulesets/$id" --input - <<<"$want" >/dev/null; report ruleset changed
else gh api -X POST "repos/$repo/rulesets" --input - <<<"$want" >/dev/null; report ruleset changed; fi
for other in $(jq -r --arg n "$name" '.[] | select(.name != $n) | .id' <<<"$list"); do
  gh api -X DELETE "repos/$repo/rulesets/$other" --silent; report "ruleset $other (hors settings.json)" changed
done

# 7. The ruleset replaces classic branch protection: remove it once the ruleset is in place.
if exists "repos/$repo/branches/main/protection"; then
  gh api -X DELETE "repos/$repo/branches/main/protection" --silent; report classic_protection changed
else report classic_protection same; fi

echo "$changes change(s)"
if [ "$changes" -gt 0 ] && [ "${GITHUB_EVENT_NAME:-}" = schedule ]; then echo "::warning::$changes setting(s) restored"; fi
