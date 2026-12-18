#!/bin/sh
# Local ADR 0032: the check of ontrack-engineering's ADR-0030, less the one cache that
# ADR allows (the grype database in the `screen` job of extra-screen.yml). Any other
# fault, or an error of the check itself, still fails.
set -u
out=$(npx --no-install ontrack-engineering-check ADR-0030 2>&1)
status=$?
printf '%s\n' "$out"
[ "$status" -eq 0 ] && exit 0
allowed='^ADR-0030: \.github/workflows/extra-screen\.yml job screen caches \(actions/cache/restore, actions/cache/save\), but it holds a write permission; remove the cache from this job \(rule 2\)$'
faults=$(printf '%s\n' "$out" | grep -c '(rule [0-9])$')
excused=$(printf '%s\n' "$out" | grep -cE "$allowed")
if [ "$excused" -gt 0 ] && [ "$faults" -eq "$excused" ]; then
  echo "ADR-0030: the screen job's grype cache is allowed by local ADR 0032"
  exit 0
fi
exit "$status"
