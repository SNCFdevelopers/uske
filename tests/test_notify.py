"""`notify`: each sink gets the journal lines it has not accepted, and a failure fails nothing."""

from __future__ import annotations

import contextlib
import io
import json
import tempfile
import threading
import typing
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

from tests.envelope import envelope
from tests.fakes.s3 import FakeS3
from uske import cli, notify
from uske.journal import DirStore, JournalError, S3Store


def line(digest: str, ts: str, state: str = "quarantine") -> dict:
    return {
        "ts": ts,
        "ref": "r",
        "digest": digest,
        "state": state,
        "ruleset": "x",
        "run": "r1",
    }


A = line("sha256:a", "2026-12-19T10:00:00Z")
B = line("sha256:b", "2026-12-19T10:01:00Z", "direct-placement")
C = line("sha256:c", "2026-12-19T10:02:00Z")
SINK = "http://sink.example/events"


class Recorder:
    def __init__(self, fail_after: int | None = None):
        self.got: list[tuple[str, dict, dict]] = []
        self.fail_after = fail_after

    def __call__(self, url, body, headers):
        if self.fail_after is not None and len(self.got) >= self.fail_after:
            raise notify.SinkError("HTTP 503")
        self.got.append((url, json.loads(body), headers))


def stores():
    with tempfile.TemporaryDirectory() as tmp:
        yield "dir", DirStore(tmp)
    yield "s3", S3Store("s3://uske/results", client=FakeS3())


class DeliverTest(unittest.TestCase):
    def test_sends_the_lines_as_written_then_only_new_ones(self):
        for name, store in stores():
            with self.subTest(store=name):
                store.append("p", [A, B], envelope=envelope())
                sent = Recorder()
                [d] = notify.deliver(store, "p", [SINK], sent)
                self.assertEqual(d.as_dict(), {"sink": SINK, "sent": 2})
                raw = [json.loads(t) for _, _, t in store.raw("p")]
                self.assertEqual([e for _, e, _ in sent.got], raw)
                self.assertEqual(sent.got[0][2]["Content-Type"], notify.CONTENT_TYPE)
                store.append("p", [C], envelope=envelope())
                again = Recorder()
                notify.deliver(store, "p", [SINK], again)
                self.assertEqual([e["subject"] for _, e, _ in again.got], ["sha256:c"])
                nothing = Recorder()
                notify.deliver(store, "p", [SINK], nothing)
                self.assertEqual(nothing.got, [])

    def test_a_failed_sink_keeps_its_lines_and_the_others_move_on(self):
        for name, store in stores():
            with self.subTest(store=name):
                store.append("p", [A, B, C], envelope=envelope())
                other = "https://other.example"

                def post(url, body, headers):
                    if url == SINK and json.loads(body)["subject"] == "sha256:b":
                        raise notify.SinkError("HTTP 503")

                first, second = notify.deliver(store, "p", [SINK, other], post)
                self.assertEqual(
                    first.as_dict(),
                    {"sink": SINK, "sent": 1, "error": "HTTP 503", "pending": 2},
                )
                self.assertEqual(second.as_dict(), {"sink": other, "sent": 3})
                retry = Recorder()
                notify.deliver(store, "p", [SINK, other], retry)
                self.assertEqual(
                    [(u, e["subject"]) for u, e, _ in retry.got],
                    [(SINK, "sha256:b"), (SINK, "sha256:c")],
                )

    def test_a_sink_that_fails_at_once_moves_no_cursor(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = DirStore(tmp)
            store.append("p", [A], envelope=envelope())
            notify.deliver(store, "p", [SINK], Recorder(fail_after=0))
            self.assertIsNone(store.get_cursor("p", notify.sink_key(SINK)))

    def test_a_cursor_not_in_the_journal_sends_everything(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = DirStore(tmp)
            store.append("p", [A, B], envelope=envelope())
            store.put_cursor("p", notify.sink_key(SINK), "gone")
            sent = Recorder()
            [d] = notify.deliver(store, "p", [SINK], sent)
            self.assertEqual(len(sent.got), 2)
            self.assertIn("not in the journal", d.notes[0])

    def test_an_unreadable_cursor_is_a_journal_error(self):
        for name, store in stores():
            with self.subTest(store=name):
                key = notify.sink_key(SINK)
                store.put_cursor("p", key, "x")
                if isinstance(store, DirStore):
                    (store.root / "cursors" / "p" / f"{key}.json").write_text("[]")
                else:
                    store.s3.objects[f"results/cursors/p/{key}.json"] = b"{"
                with self.assertRaises(JournalError):
                    store.get_cursor("p", key)

    def test_cursors_are_no_policy_under_s3(self):
        store = S3Store("s3://uske/results", client=FakeS3())
        store.append("p", [A], envelope=envelope())
        store.put_cursor("p", "k", "id")
        self.assertEqual(store.names(), ["p"])
        with self.assertRaises(JournalError):
            store.read("cursors")


class SinksTest(unittest.TestCase):
    def test_flags_win_over_the_environment(self):
        self.assertEqual(notify.sinks(["http://a"], "http://b"), ["http://a"])
        self.assertEqual(
            notify.sinks(None, "http://b, https://c\nhttp://b"),
            ["http://b", "https://c"],
        )
        self.assertEqual(notify.sinks(None, None), [])

    def test_refuses_what_is_not_an_http_url(self):
        for bad in ("ftp://a", "a.example", "https://user:pw@a.example"):
            with self.subTest(bad=bad), self.assertRaises(notify.ConfigError):
                notify.sinks([bad], None)

    def test_the_key_hides_the_url(self):
        key = notify.sink_key("https://a.example/hook?token=s3cr3t")
        self.assertNotIn("s3cr3t", key)
        self.assertEqual(len(key), 16)


class Sink(BaseHTTPRequestHandler):
    codes: typing.ClassVar[list[int]] = []
    got: typing.ClassVar[list[tuple[dict, str]]] = []

    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        Sink.got.append((json.loads(body), self.headers.get("Authorization", "")))
        self.send_response(Sink.codes.pop(0) if Sink.codes else 202)
        self.end_headers()

    def log_message(self, *args):
        pass


class CommandTest(unittest.TestCase):
    def setUp(self):
        Sink.codes, Sink.got = [], []
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Sink)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}/"
        self.addCleanup(self.httpd.server_close)
        self.addCleanup(self.httpd.shutdown)

    def run_cli(self, *argv, env=None):
        out, err = io.StringIO(), io.StringIO()
        with (
            mock.patch.dict("os.environ", env or {}),
            contextlib.redirect_stdout(out),
            contextlib.redirect_stderr(err),
        ):
            code = cli.main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def test_posts_over_http_and_exits_0_when_the_sink_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            DirStore(tmp).append("p", [A, B], envelope=envelope())
            Sink.codes = [202, 500]
            code, out, err = self.run_cli(
                "notify",
                "--results",
                tmp,
                env={"USKE_NOTIFY_SINKS": self.url, "USKE_NOTIFY_TOKEN": "t"},
            )
            self.assertEqual(code, 0)
            self.assertEqual(
                json.loads(out),
                [
                    {
                        "policy": "p",
                        "sink": self.url,
                        "sent": 1,
                        "error": "HTTP 500",
                        "pending": 1,
                    }
                ],
            )
            self.assertIn("1 line(s) kept for the next screening", err)
            self.assertEqual(Sink.got[0][1], "Bearer t")
            code, out, _ = self.run_cli("notify", "--results", tmp, "--sink", self.url)
            self.assertEqual(json.loads(out)[0]["sent"], 1)
            self.assertEqual(Sink.got[-1][0]["subject"], "sha256:b")

    def test_an_unreachable_sink_is_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            DirStore(tmp).append("p", [A], envelope=envelope())
            self.httpd.shutdown()
            self.httpd.server_close()
            code, out, _ = self.run_cli("notify", "--results", tmp, "--sink", self.url)
            self.assertEqual(code, 0)
            self.assertIn("error", json.loads(out)[0])

    def test_without_a_sink_nothing_is_sent(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, out, err = self.run_cli(
                "notify", "--results", tmp, env={"USKE_NOTIFY_SINKS": ""}
            )
            self.assertEqual((code, json.loads(out)), (0, []))
            self.assertIn("no sink", err)

    def test_usage_failures_exit_1(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, _, err = self.run_cli("notify", "--results", tmp, "--sink", "ftp://x")
            self.assertEqual(code, 1)
            code, _, err = self.run_cli(
                "notify", "--results", tmp, "--sink", self.url, "--policy-name", "nope"
            )
            self.assertEqual(code, 1)
            self.assertIn("no journal for: nope", err)


class ManifestTest(unittest.TestCase):
    """The child Workflow notifies after its policy, and a failed notify fails nothing."""

    def test_the_notify_step(self):
        from pathlib import Path

        import yaml

        path = (
            Path(__file__).parent.parent / "deploy" / "base" / "workflowtemplate.yaml"
        )
        child = next(
            d
            for d in yaml.safe_load_all(path.read_text())
            if d["metadata"]["name"] == "uske-policy"
        )
        templates = {t["name"]: t for t in child["spec"]["templates"]}
        groups = [[s["name"] for s in g] for g in templates["main"]["steps"]]
        self.assertEqual(groups, [["policy"], ["notify"], ["failed", "done"]])
        step = templates["main"]["steps"][1][0]
        self.assertEqual(step["continueOn"], {"failed": True, "error": True})
        self.assertNotIn("when", step)  # after a failed policy too
        env = {
            e["name"]: e["valueFrom"] for e in templates["notify"]["container"]["env"]
        }
        self.assertTrue(env["USKE_NOTIFY_SINKS"]["configMapKeyRef"]["optional"])
        self.assertTrue(env["USKE_NOTIFY_TOKEN"]["secretKeyRef"]["optional"])
        self.assertNotIn("USKE_INSTANCE", env)  # notify writes no journal line
