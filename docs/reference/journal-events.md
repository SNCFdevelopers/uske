# Journal events

Each line of a journal is a [CloudEvent 1.0](https://github.com/cloudevents/spec/blob/v1.0.2/cloudevents/spec.md)
in structured JSON mode, on one line ([ADR 0033](../adr/local/0033-journal-lines-are-cloudevents.md)).
An adapter that carries decisions to another tool receives these same lines.

```json
{"specversion": "1.0", "id": "<sha-256>", "source": "https://github.com/acme/policies/policies/redis-7",
 "type": "io.github.sncfdevelopers.uske.decision.recorded", "subject": "sha256:…",
 "time": "2026-12-19T10:00:00Z", "datacontenttype": "application/json",
 "dataschema": "https://raw.githubusercontent.com/SNCFdevelopers/uske/main/docs/reference/schemas/journal-data-v3.schema.json",
 "data": {"ref": "docker.io/library/redis:7", "state": "rejected", "ruleset": "…",
          "reason": "cve/critical", "report": "reports/…", "run": "…", "owners": ["group:default/team-a"]}}
```

The example is wrapped for reading; the journal holds it on one line.

| Attribute | Value |
| --- | --- |
| `type` | One of the [four types](#types) below. The state is in `data.state` only. |
| `source` | `<instance>/policies/<policy>`. The instance comes from `--instance` or `USKE_INSTANCE`. |
| `subject` | The image digest. `source` and `subject` together name one image under one policy. |
| `time` | When `uske` wrote the line. A line written by hand keeps its author's date in `data.ts_origin`. |
| `id` | SHA-256, in hexadecimal, of the event's JSON without `id`, keys sorted, no whitespace. A resent line keeps its id. |
| `data` | The line's keys ([reasons](reasons.md)), and `owners`: the policy's owners, Backstage entity refs. Schema: [`journal-data-v3.schema.json`](schemas/journal-data-v3.schema.json). [Version 2](schemas/journal-data-v2.schema.json) knew neither a signed verdict nor a removed image. [Version 1](schemas/journal-data-v1.schema.json) named the `rejected` state `quarantine`. |

## Types

Each type starts with `io.github.sncfdevelopers.uske.`.

| Type | Written when | Key that says so |
| --- | --- | --- |
| `decision.recorded` | `uske` or a person decided on the image. `standing: true` when it was already placed. | none of the three below |
| `placement.recorded` | `knock` placed the image | `placed`, the digest written |
| `verdict.signed` | `knock` signed a new verdict on a placed image | `signed`, its digest |
| `placement.removed` | `knock` no longer finds the image in the registry | `removed`, its digest |

The last three decide nothing. They carry `destination`, the repository the image is in. The first
two of them carry `report`, the one the signed verdict rests on. `analyzed_at` on a decision is the date of
its findings: a replayed playbook keeps it, a [renewal](../how-to/operate.md#renew-the-verdicts)
gives a new one. A renewal's decision is on the placed digest, `standing: true`, with the source's
digest in `source`.

## Naming the instance

Every command that writes the journal needs the instance URI: `record`,
`replay-record`, `import`, `renew`, and `screen`
unless `--judge-only`. It must be absolute, without query, fragment or final `/`.

| Where | How |
| --- | --- |
| Cluster | Key `USKE_INSTANCE` of the ConfigMap `uske-journal` (the bench sets `urn:uske:kind`). |
| GitHub workflow | Set by `extra-screen.yml`: the calling repository's URL. |
| Workstation | `export USKE_INSTANCE=<URI>`, or `--instance <URI>`. |

## Lines written by hand

A line in `<policy>.journal.jsonl` stays a flat JSON object. `uske import` wraps it in the
envelope when it pours it into the journal. A flat line found in a journal is refused as
unreadable.
