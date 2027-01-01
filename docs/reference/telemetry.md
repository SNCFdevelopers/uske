# Telemetry

`uske` tells operators over [OpenTelemetry](https://opentelemetry.io/) when each policy last went
through. This page is the contract: the signals, and the alerts to build on them. No backend is
assumed.

## Turn it on

Only the standard variables of the OpenTelemetry SDK count:

| Variable | Meaning |
| --- | --- |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | The address of a collector, such as `http://otel-collector:4318`. Unset or empty: nothing is sent. |
| `OTEL_EXPORTER_OTLP_HEADERS` | The headers the collector asks for, such as a token. |
| `OTEL_RESOURCE_ATTRIBUTES` | Attributes of your own, added to every signal. |
| `OTEL_SDK_DISABLED` | `true`: nothing is sent, whatever the endpoint. |

`uske` speaks OTLP over `http/protobuf` only. The image holds what it needs. Elsewhere, install the
extra: `pip install "uske[otel] @ git+https://github.com/SNCFdevelopers/uske"`.

In the cluster, put these variables in a ConfigMap named `uske-telemetry`, and the headers in a
Secret of the same name. Both are optional, and the next screening reads them. Argo's executor reads
them too, in the same pod: a collector that accepts traces also receives its spans.

**Telemetry never changes a decision or an exit code.** The export happens once, when the process
ends, and is given up after 5 seconds. What could not be sent is reported on stderr, on a line that
starts with `telemetry:`.

## Resource

| Attribute | Value |
| --- | --- |
| `service.name` | `uske` |
| `service.version` | The version of `uske` |
| `service.instance.id` | `USKE_INSTANCE`, the [instance](../glossary.md). It is the same from run to run, so a gauge stays one series. |

`OTEL_RESOURCE_ATTRIBUTES` cannot override these three.

## Gauges

| Name | Unit | Attribute | Value |
| --- | --- | --- | --- |
| `uske.screen.last_success_time` | `s` | `knock.policy.name` | The Unix time at which the policy's last successful pass ended |

A pass succeeds when the tools worked, whatever they decided: **a pass that refuses every image is a
success**. A pass that fails sends nothing, nor does `uske screen --judge-only`, which places nothing.

Each pass pushes the gauge once. Read its last known value over a day or more: some backends forget
a value after a few minutes.

## Alert intents

An intent says when to alert, in words. Translate it for your backend.

### Policy not screened

| | |
| --- | --- |
| Fires when | A policy's last successful pass is too old, **or** no data is left |
| Default threshold | Three periods of the `CronWorkflow`: 15 minutes |
| First check | Is the `CronWorkflow` `uske` suspended, or failing? `argo -n <ns> cron get uske`, then `argo -n <ns> list` |

The second condition matters most. A stopped `uske` sends nothing, and a rule that only reads the
value sees nothing wrong.

Raise the threshold if a whole screening lasts longer than one period. The next screening waits for
it, so a policy is late without any failure.

A policy that never went through has no gauge, so no rule sees it while the others report.

## Example: the kind bench

`mise run bench:up` installs a collector and Prometheus
([`deploy/kind/telemetry.yaml`](../../deploy/kind/telemetry.yaml)). It is an example, not a part of
the product.

- [`alerts.yml`](../../deploy/kind/telemetry/alerts.yml) writes the intent in PromQL. The gauge is
  named `uske_screen_last_success_time_seconds` there.
- The bench's `CronWorkflow` is suspended, so the alert is on until you start a screening, and again
  15 minutes after it.
- To see it, run `kubectl -n uske port-forward svc/prometheus 9090:9090`, then open
  <http://localhost:9090/alerts>.
