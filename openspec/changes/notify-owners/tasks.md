## 1. Delivery

- [x] 1.1 `uske/notify.py`: sinks, cursor key, HTTP post, `deliver`.
- [x] 1.2 Stores: `get_cursor` and `put_cursor`; `cursors` reserved under S3.
- [x] 1.3 `uske notify`: exits 0 on a failed sink, 1 on a bad sink or journal.

## 2. GitHub Issues

- [x] 2.1 `uske/github_issues.py`: configuration, issue state, rendering, GitHub calls.
- [x] 2.2 `uske/receive.py`: structured and batched modes, bearer token, one request at a time.
- [x] 2.3 `uske adapt github --listen | --results`.

## 3. Deployment and docs

- [x] 3.1 `notify` step in `uske-policy`, ConfigMap and Secret `uske-notify`, optional.
- [x] 3.2 `extra-notify.yml`, opt-in; the bench calls it on a manual run.
- [x] 3.3 ADR 0034, reference page, operate and GitHub guides, arc42 section 9, glossary.

## 4. Proof

- [ ] 4.1 Pull request green, then archive this change.
- [ ] 4.2 A manual run of `extra-screen-example` opens an issue on a blocked image (done by hand on 2026-12-19: #145).
