"""What `uske` tells operators over OpenTelemetry: docs/reference/telemetry.md is its contract.

Only the standard variables of the SDK turn it on. Without an endpoint, every call goes to the
no-op meter of the API and the SDK is never imported. Nothing here raises or lasts: telemetry
never changes a decision, an exit code, nor the end of a screening by more than `TIMEOUT`.
"""

from __future__ import annotations

import math
import os
import sys
import threading
import time
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager

from opentelemetry.metrics import Meter, NoOpMeterProvider

from uske import __version__

TIMEOUT = (
    5.0  # seconds, for the whole export at exit, name resolution and retries included
)
PROTOCOL = "http/protobuf"  # the one exporter the extra installs


def _say(message: str) -> None:
    print(f"telemetry: {message}", file=sys.stderr)


def enabled(env: Mapping[str, str]) -> bool:
    """Whether an operator asked for metrics. An empty variable counts as unset, as in the SDK."""
    if env.get("OTEL_SDK_DISABLED", "").strip().lower() == "true":
        return False
    return any(
        env.get(name, "").strip()
        for name in (
            "OTEL_EXPORTER_OTLP_METRICS_ENDPOINT",
            "OTEL_EXPORTER_OTLP_ENDPOINT",
        )
    )


def _provider(instance: str):
    """The SDK's provider. It exports only when flushed: a process is one pass, or a few."""
    from opentelemetry.exporter.otlp.proto.http.metric_exporter import (
        OTLPMetricExporter,
    )
    from opentelemetry.sdk.metrics import MeterProvider
    from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
    from opentelemetry.sdk.resources import Resource

    resource = {
        "service.name": "uske",
        "service.version": __version__,
        "service.instance.id": instance,  # stable: a random one is a new series per process
    }
    return MeterProvider(
        metric_readers=[
            PeriodicExportingMetricReader(
                OTLPMetricExporter(), export_interval_millis=math.inf
            )
        ],
        resource=Resource.create(resource),  # wins over OTEL_RESOURCE_ATTRIBUTES
        shutdown_on_exit=False,  # its own exit handler has no bound
    )


def _bounded(flush: Callable[[], object]) -> None:
    """`flush`, given up after TIMEOUT: a daemon thread, which the exit of the process ends."""

    def run() -> None:
        try:
            flush()
        except Exception as exc:  # noqa: BLE001 - a lost signal is never a failed screening
            _say(f"not sent: {type(exc).__name__}: {exc}")

    thread = threading.Thread(target=run, name="uske-telemetry", daemon=True)
    thread.start()
    thread.join(TIMEOUT)
    if thread.is_alive():
        _say(f"not sent: no answer from the collector in {TIMEOUT:g} s")


@contextmanager
def session(instance: str) -> Iterator[Meter]:
    """The meter of this process, flushed on the way out, also after a failure."""
    provider = None
    if enabled(os.environ):
        protocol = (
            os.environ.get("OTEL_EXPORTER_OTLP_METRICS_PROTOCOL", "").strip()
            or os.environ.get("OTEL_EXPORTER_OTLP_PROTOCOL", "").strip()
            or PROTOCOL
        )
        try:
            if protocol != PROTOCOL:
                _say(f"off: uske speaks OTLP over {PROTOCOL}, not {protocol}")
            else:
                provider = _provider(instance)
        except ImportError:
            _say(
                "off: an endpoint is set, but uske was installed without its extra otel"
            )
        except Exception as exc:  # noqa: BLE001 - a malformed OTEL_* variable, for one
            _say(f"off: {type(exc).__name__}: {exc}")
    try:
        yield (provider or NoOpMeterProvider()).get_meter("uske")
    finally:
        if provider is not None:
            _bounded(provider.force_flush)


def screened(meter: Meter, policy: str) -> None:
    """A pass of `policy` just succeeded: the tools worked, whatever the verdicts."""
    meter.create_gauge(
        "uske.screen.last_success_time",
        unit="s",
        description="Unix time at which the last successful pass of a policy ended",
    ).set(int(time.time()), {"knock.policy.name": policy})
