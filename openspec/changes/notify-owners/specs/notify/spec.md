## ADDED Requirements

### Requirement: notify sends the lines a sink has not accepted

`uske notify --results <store>` SHALL post, for each policy (or each `--policy-name`), every
journal line after the sink's cursor to each sink, in journal order, unchanged, one per HTTP
POST, with `Content-Type: application/cloudevents+json; charset=UTF-8`. Sinks SHALL come from
`--sink`, or else from `USKE_NOTIFY_SINKS`. With no sink, it SHALL send nothing and exit 0. When
`USKE_NOTIFY_TOKEN` is set, each request SHALL carry it as a bearer token.

#### Scenario: Only new lines

- **GIVEN** a sink that accepted lines A and B of policy `p`
- **WHEN** line C is written and `uske notify` runs
- **THEN** the sink receives C only

### Requirement: A cursor per policy and sink

After a sink accepts lines, the id of the last one SHALL be stored as
`cursors/<policy>/<key>.json` under the store, where `<key>` is the first 16 hexadecimal digits
of the SHA-256 of the sink URL. Under an S3 prefix, `cursors` MUST NOT be read as a policy. A
cursor whose id is not in the journal SHALL make `notify` send every line, and say so on stderr.

#### Scenario: A sink fails on the second line

- **GIVEN** lines A, B and C, and a sink that answers 503 to B
- **WHEN** `uske notify` runs, then runs again once the sink is back
- **THEN** the first run sends A, the second sends B and C

### Requirement: A failed delivery never fails the screening

A sink that answers outside 2xx, or cannot be reached, SHALL be reported on stdout (`error`,
`pending`) and stderr, and `notify` SHALL exit 0. It SHALL exit 1 only on an invalid sink URL,
an unknown `--policy-name` or an unreadable journal or cursor. In the cluster, the `notify` step
SHALL run after each policy, failed or not, and its failure SHALL NOT fail the child Workflow.

#### Scenario: A sink is down

- **WHEN** `uske notify` runs and the only sink refuses the connection
- **THEN** it exits 0 and reports the sink's error and the lines kept

### Requirement: One GitHub issue per owner and policy

`uske adapt github` SHALL keep one issue per (owner, policy), labelled `uske`, in the repository
its configuration maps the owner to, or the default repository. An event with no owner SHALL go
to the default repository under the owner `(unowned)`. The issue SHALL list each image whose
last event is a `quarantine`, or carries `uske/transformation-refused`,
`uske/remediation-undeclared` or `uske/unknown-track`, with its reference, digest, state,
reason, time and report. Those three reasons SHALL appear under "Fix the policy", the other
quarantines under "Wait for a fixed image, or record an exception", each with the lines to
merge to reopen an image or record an exception. The issue SHALL be opened at its first listed image, updated when the list changes, closed (`completed`)
when the list is empty, and reopened when an image enters it again. No issue SHALL be opened
for an owner and policy with no listed image.

#### Scenario: A quarantine, then an exception

- **GIVEN** owner `group:default/team-a` mapped to `acme/team-a`
- **WHEN** the adapter receives a `quarantine` event on digest D of policy `redis-7`, then a
  later `placed-by-exception` event on D
- **THEN** an issue is opened in `acme/team-a` listing D, then closed

### Requirement: The operators hear of what stays inconclusive

Every other `inconclusive` event, a reopening aside, SHALL be listed only in one issue per
policy under the owner `(operators)`, in `operators_repository` or else the default repository,
once the image's last `inconclusive_after` events (2 by default) were all such events. Any other
event SHALL break the streak. An owner's issue MUST NOT list them.

#### Scenario: A judge that fails twice

- **WHEN** an image is `inconclusive` with reason `regis/exit-1` in two screenings in a row
- **THEN** the operators' issue lists it after the second, and no owner's issue does

### Requirement: The adapter keeps nothing between calls

The issue SHALL carry its key (source, owner) and its state in hidden comments: per digest, the
time of its last event and what the issue lists. An event older than the stored time for its
digest SHALL change nothing. Applying the same events twice SHALL make no GitHub write.

#### Scenario: A replayed journal

- **WHEN** `uske adapt github --results <store>` runs twice on the same journal
- **THEN** the second run writes nothing to GitHub

### Requirement: The adapter receives notify over HTTP

`uske adapt github --listen [host]:port` SHALL accept the structured and batched content modes,
apply one request at a time, and answer 200 once applied, 400 for an event uske does not write,
415 for another content type, 502 when GitHub fails, and 401 without the bearer token
`USKE_ADAPTER_TOKEN` when it is set. It SHALL authenticate to GitHub with `GITHUB_TOKEN` only.

#### Scenario: GitHub is down

- **WHEN** GitHub answers 5xx while the adapter applies an event
- **THEN** the adapter answers 502, and `notify` keeps the event for the next screening

### Requirement: Issues from GitHub Actions are opt-in

`extra-screen.yml` MUST NOT hold `issues: write`. The reusable workflow `extra-notify.yml` SHALL
replay the calling repository's journal branch into the adapter, in a job holding only
`contents: read` and `issues: write`. Without a `config` input, every issue SHALL go to the
calling repository.

#### Scenario: A caller that does not opt in

- **WHEN** a repository calls only `extra-screen.yml`
- **THEN** it grants no `issues` permission and no issue is opened
