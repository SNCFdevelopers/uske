# Notify and adapters

`uske notify` sends each policy's new [journal events](journal-events.md) to the sinks you name.
An adapter behind a sink carries them to a team's tool. The first adapter keeps GitHub issues
([ADR 0034](../adr/local/0034-notify-sends-journal-events.md)).

## `uske notify`

```bash
uske notify --results s3://<bucket>/<prefix> [--policy-name <name>]... [--sink <url>]...
```

| Setting | Meaning |
| --- | --- |
| `--sink`, else `USKE_NOTIFY_SINKS` | The sink URLs, `http` or `https`, separated by spaces, commas or new lines. None: nothing is sent. |
| `USKE_NOTIFY_TOKEN` | Sent to every sink as `Authorization: Bearer <token>`. |
| `cursors/<policy>/<key>.json` | Under the store: the id of the last event the sink accepted. `<key>` hashes the URL. |

Each event goes in its own POST, unchanged, in the CloudEvents structured mode
(`application/cloudevents+json`). A sink that answers outside 2xx keeps its remaining lines for
the next run. The output names it with `error` and `pending`, and the exit code stays 0.

## `uske adapt github`

An issue lists what is blocked, in sections by the action it needs. It closes when none is
left. The issue holds its own state in hidden comments, so a replayed or resent event changes
nothing.

| Last event on the image | Who | Section |
| --- | --- | --- |
| reason `uske/transformation-refused`, `uske/remediation-undeclared` or `uske/unknown-track` | owners | Fix the policy |
| `rejected` or `remediation-required` on an image already placed (`standing`) | owners | Replace an image already placed |
| `inconclusive` on an image already placed | operators, at once | Analyze a placed image again |
| reason `uske/report-altered` on a source | operators, at once | Find who altered a kept report |
| any other `rejected` | owners | Wait for a fixed image, or record an exception |
| any other `inconclusive`, `inconclusive_after` screenings in a row | operators | Fix the screening |
| `direct-placement`, any other `remediation-required`, a reopening, a closure by hand, a placed image gone from the registry | nobody | off the issue |

The owners get one issue per owner and policy. The operators get one per policy, in
`operators_repository`. In `--listen` mode, a streak counted before the operators' issue exists
lives in memory: after a restart, the image is listed one screening later.

```yaml
default_repository: acme/policies     # an owner not listed, and lines without owners
repositories:                         # Backstage entity ref -> owner/name
  group:default/team-a: acme/team-a
operators_repository: acme/uske-ops   # optional; default default_repository
inconclusive_after: 2                 # default
reports_url: https://github.com/acme/policies/blob/uske-journal   # optional
label: uske                           # default
```

| Mode | Use |
| --- | --- |
| `--listen [host]:port` | A server that `notify` posts to. `USKE_ADAPTER_TOKEN` makes it require that bearer token. Answers 502 when GitHub fails, so `notify` sends the event again. |
| `--results <store>` | Replays every line of the journals. Used by `extra-notify.yml`. |

The adapter reads `GITHUB_TOKEN`, a GitHub App installation token or a token with
`issues: write` on the mapped repositories, never more. `GITHUB_API_URL` points it at a GitHub
Enterprise Server.
