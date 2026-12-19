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

One issue per owner and policy, labelled `uske`. It lists the images whose last event is in one
of `states`, and closes when none is left. The issue holds its own state in hidden comments, so
a replayed or resent event changes nothing.

```yaml
default_repository: acme/policies     # an owner not listed, and lines without owners
repositories:                         # Backstage entity ref -> owner/name
  group:default/team-a: acme/team-a
states: [quarantine]                  # default; add inconclusive to follow it too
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
