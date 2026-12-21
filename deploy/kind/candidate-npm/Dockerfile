# Repaired, then refused (deploy/kind/repair/hub-refusee.yaml): old system packages, which
# `upgradePackages` upgrades, and the metadata of an npm package with a high vulnerability
# (CVE-2021-3807), which it cannot touch. The base stays old on purpose: never bump it.
FROM alpine:3.18.0@sha256:02bb6f428431fbc2809c5d1b41eab5a68350194fb508869a33cb1af4444c9b11
COPY <<EOF /app/node_modules/ansi-regex/package.json
{"name": "ansi-regex", "version": "3.0.0", "license": "MIT"}
EOF
