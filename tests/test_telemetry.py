"""`telemetry`: a successful pass reaches the collector, and a broken one changes nothing."""

from __future__ import annotations

import contextlib
import io
import os
import re
import socket
import subprocess
import sys
import threading
import time
import tomllib
import typing
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from opentelemetry.proto.collector.metrics.v1.metrics_service_pb2 import (
    ExportMetricsServiceRequest,
)

import uske
from tests.envelope import INSTANCE
from tests.test_screen import D1, D2, D3, FIXTURES, REDISTRIBUTION, STANDARD, Fakes
from uske import cli, telemetry

ROOT = Path(__file__).resolve().parent.parent
ENDPOINT = "OTEL_EXPORTER_OTLP_ENDPOINT"


class Collector:
    """An OTLP/HTTP receiver that keeps what it gets."""

    def __init__(self, test: unittest.TestCase) -> None:
        self.requests: list[ExportMetricsServiceRequest] = []
        got = self.requests

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"]))
                got.append(ExportMetricsServiceRequest.FromString(body))
                self.send_response(200)
                self.end_headers()

            def log_message(self, *args: typing.Any) -> None:
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        test.addCleanup(server.server_close)
        test.addCleanup(server.shutdown)
        self.url = f"http://127.0.0.1:{server.server_port}"

    def points(self) -> dict[str, int]:
        """Policy -> value, every point received."""
        return {
            p.attributes[0].value.string_value: p.as_int
            for request in self.requests
            for resource in request.resource_metrics
            for scope in resource.scope_metrics
            for metric in scope.metrics
            if metric.name == "uske.screen.last_success_time"
            for p in metric.gauge.data_points
            if [a.key for a in p.attributes] == ["knock.policy.name"]
        }

    def resource(self) -> dict[str, str]:
        (resource,) = self.requests[0].resource_metrics
        return {a.key: a.value.string_value for a in resource.resource.attributes}


class Screen(Fakes):
    """`uske screen`, against the fake tools."""

    def setUp(self) -> None:
        super().setUp()
        self.collector = Collector(self)
        os.environ[ENDPOINT] = self.collector.url

    def test_a_pass_that_refuses_every_image_is_a_success(self):
        self.verdicts(**dict.fromkeys((D1, D2, D3), "rejected"))
        before = int(time.time())
        code, [summary], _ = self.screen("--policy", str(STANDARD))
        self.assertEqual((code, summary["approved"]), (0, 0))
        points = self.collector.points()
        self.assertEqual(list(points), [summary["policy"]])
        self.assertTrue(before <= points[summary["policy"]] <= time.time())

    def test_only_the_policies_that_went_through_are_told(self):
        os.environ["FAKE_FAIL"] = "plan:fixture-standard"
        code, lines, _ = self.screen("--policies", str(FIXTURES))
        outcomes = {line["policy"]: line["outcome"] for line in lines}
        self.assertEqual((code, outcomes["fixture-standard"]), (1, "failed"))
        self.assertEqual(
            set(self.collector.points()),
            {name for name, outcome in outcomes.items() if outcome == "ok"},
        )

    def test_judging_only_is_no_pass(self):
        code, _, _ = self.screen("--policy", str(REDISTRIBUTION), "--judge-only")
        self.assertEqual((code, self.collector.requests), (0, []))


class Step(unittest.TestCase):
    """`uske screened`, the workflow's step."""

    def run_step(self, env: dict[str, str]) -> tuple[int, str]:
        err = io.StringIO()
        with (
            mock.patch.dict(os.environ, {"USKE_INSTANCE": INSTANCE, **env}),
            contextlib.redirect_stderr(err),
        ):
            return cli.main(["screened", "--policy-name", "redis"]), err.getvalue()

    def test_the_resource_is_the_same_from_run_to_run(self):
        collector = Collector(self)
        spoofed = "service.instance.id=other,deployment.environment.name=bench"
        code, err = self.run_step(
            {ENDPOINT: collector.url, "OTEL_RESOURCE_ATTRIBUTES": spoofed}
        )
        self.assertEqual((code, err, list(collector.points())), (0, "", ["redis"]))
        resource = collector.resource()
        self.assertEqual(resource["service.name"], "uske")
        self.assertEqual(resource["service.version"], uske.__version__)
        self.assertEqual(resource["service.instance.id"], INSTANCE)
        self.assertEqual(resource["deployment.environment.name"], "bench")

    def test_nothing_is_sent_unless_asked(self):
        collector = Collector(self)
        for env in (
            {},
            {ENDPOINT: ""},
            {ENDPOINT: collector.url, "OTEL_SDK_DISABLED": "true"},
        ):
            with self.subTest(env=env):
                self.assertEqual(self.run_step(env), (0, ""))
        self.assertEqual(collector.requests, [])

    def test_a_silent_collector_holds_the_exit_no_longer_than_the_bound(self):
        silent = socket.create_server(("127.0.0.1", 0))  # accepts, never answers
        self.addCleanup(silent.close)
        url = f"http://127.0.0.1:{silent.getsockname()[1]}"
        with mock.patch.object(telemetry, "TIMEOUT", 0.3):
            start = time.monotonic()
            code, err = self.run_step({ENDPOINT: url})
        self.assertLess(time.monotonic() - start, 3)
        self.assertEqual(code, 0)
        self.assertIn("telemetry: not sent", err)

    def test_what_cannot_work_is_said_and_fails_nothing(self):
        endpoint = {ENDPOINT: "http://127.0.0.1:9"}
        for env, said in (
            ({"USKE_INSTANCE": ""}, "USKE_INSTANCE"),
            ({"OTEL_EXPORTER_OTLP_PROTOCOL": "grpc"}, "not grpc"),
        ):
            with self.subTest(env=env):
                code, err = self.run_step(endpoint | env)
                self.assertEqual(code, 0)
                self.assertRegex(err, f"^telemetry: off: .*{re.escape(said)}")
        for error, said in (
            (ImportError(), "extra otel"),
            (ValueError("bad"), "ValueError: bad"),
        ):
            with (
                self.subTest(error=error),
                mock.patch.object(telemetry, "_provider", side_effect=error),
            ):
                code, err = self.run_step(endpoint)
                self.assertEqual(code, 0)
                self.assertIn(said, err)

    def test_an_export_that_breaks_fails_nothing(self):
        provider = mock.Mock()
        provider.force_flush.side_effect = RuntimeError("broken")
        with mock.patch.object(telemetry, "_provider", return_value=provider):
            code, err = self.run_step({ENDPOINT: "http://127.0.0.1:9"})
        self.assertEqual(
            (code, err), (0, "telemetry: not sent: RuntimeError: broken\n")
        )


class Package(unittest.TestCase):
    def test_without_an_endpoint_the_sdk_is_not_even_imported(self):
        """The extra is optional: the API is the only hard dependency."""
        script = (
            "import sys; from uske import cli; "
            "code = cli.main(['screened', '--policy-name', 'p']); "
            "sys.exit(code or any(m.startswith('opentelemetry.sdk') for m in sys.modules))"
        )
        env = {k: v for k, v in os.environ.items() if not k.startswith("OTEL_")}
        done = subprocess.run(
            [sys.executable, "-c", script], cwd=ROOT, env=env, check=False
        )
        self.assertEqual(done.returncode, 0)

    def test_the_version_told_is_the_version_released(self):
        project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
        self.assertEqual(uske.__version__, project["version"])


if __name__ == "__main__":
    unittest.main()
