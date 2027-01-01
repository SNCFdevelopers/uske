"""The two journal stores read and write the same lines; the S3 one only adds immutable segments."""

from __future__ import annotations

import contextlib
import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from botocore.exceptions import ClientError, EndpointConnectionError, NoCredentialsError

from tests.envelope import INSTANCE, dumps
from tests.fakes.s3 import FakeS3
from uske import cli, events
from uske.journal import DirStore, JournalError, S3Store, open_store

POLICY = Path(__file__).parent / "fixtures" / "policies" / "standard.yaml"
PLAYBOOKS = Path(__file__).parent / "fixtures" / "repo" / "playbooks"


def line(digest, ts, state="sound", run="r1"):
    return {
        "ts": ts,
        "ref": "r",
        "digest": digest,
        "state": state,
        "ruleset": "x",
        "run": run,
    }


A = line("A", "2026-11-14T05:00:00Z")
B = line("B", "2026-11-14T05:01:00Z")
ENV = events.Envelope(INSTANCE, "p")


class StoreCase(unittest.TestCase):
    def stores(self):
        """Yield (name, store, fake) for both stores."""
        with tempfile.TemporaryDirectory() as tmp:
            yield "dir", DirStore(tmp), None
            fake = FakeS3()
            yield "s3", S3Store("s3://uske/results", client=fake), fake

    def s3(self):
        fake = FakeS3()
        return S3Store("s3://uske/results", client=fake), fake


class JournalTest(StoreCase):
    def test_same_lines_on_both_stores(self):
        for name, store, _ in self.stores():
            with self.subTest(store=name):
                self.assertEqual(store.append("p", [A], envelope=ENV), (1, []))
                self.assertEqual(store.append("p", [B], envelope=ENV), (1, []))
                self.assertEqual([x["digest"] for x in store.read("p")], ["A", "B"])
                self.assertEqual(len(store.raw("p")), 2)

    def test_two_writes_two_segments(self):
        store, fake = self.s3()
        stamps = iter(["20261114T050000000000Z", "20261114T050001000000Z"])
        with mock.patch("uske.journal.datetime") as dt:
            dt.now.side_effect = lambda tz=None: mock.Mock(
                strftime=lambda f: next(stamps)
            )
            store.append("p", [A], envelope=ENV)
            (first,) = fake.objects
            before = fake.objects[first]
            store.append("p", [B], envelope=ENV)
        keys = sorted(fake.objects)
        self.assertEqual(len(keys), 2)
        for k in keys:
            self.assertRegex(k, r"^results/p/\d{8}T\d{12}Z-r1-[0-9a-f]{8}\.jsonl$")
        self.assertEqual(fake.objects[first], before)
        self.assertEqual([x["digest"] for x in store.read("p")], ["A", "B"])

    def test_segments_read_in_key_order(self):
        store, fake = self.s3()
        fake.objects["results/p/2-b.jsonl"] = (dumps(B) + "\n").encode()
        fake.objects["results/p/1-a.jsonl"] = (dumps(A) + "\r\n\n").encode()
        self.assertEqual([x["digest"] for x in store.read("p")], ["A", "B"])

    def test_replay_writes_nothing(self):
        for name, store, fake in self.stores():
            with self.subTest(store=name):
                store.append("p", [A], envelope=ENV)
                count = len(fake.objects) if fake else None
                self.assertEqual(store.append("p", [A], envelope=ENV), (0, []))
                if fake:
                    self.assertEqual(len(fake.objects), count)

    def test_refused_write(self):
        store, fake = self.s3()
        fake.fail_puts = True
        with self.assertRaises(JournalError):
            store.append("p", [A], envelope=ENV)

    def test_unversioned_bucket(self):
        store, fake = self.s3()
        fake.versioning = "Suspended"
        for call in (
            lambda: store.append("p", [A], envelope=ENV),
            lambda: store.put_report("reports/p/d/x.html", b"<html/>"),
        ):
            with self.assertRaises(JournalError) as cm:
                call()
            self.assertIn("uske", str(cm.exception))
            self.assertIn("versioning", str(cm.exception))
        self.assertEqual(fake.objects, {})

    def test_versioning_unreadable(self):
        store, fake = self.s3()
        denied = ClientError({"Error": {"Code": "403"}}, "GetBucketVersioning")
        fake.get_bucket_versioning = mock.Mock(side_effect=denied)
        with self.assertRaises(JournalError):
            store.append("p", [A], envelope=ENV)

    def test_report_never_rewritten(self):
        for name, store, _ in self.stores():
            with self.subTest(store=name):
                rel = "reports/p/d/x.html"
                self.assertFalse(store.report_exists(rel))
                store.put_report(rel, b"<html/>")
                self.assertTrue(store.report_exists(rel))
                with self.assertRaises(
                    JournalError if name == "s3" else FileExistsError
                ):
                    store.put_report(rel, b"<html/>")

    def test_names_skip_reports(self):
        for name, store, fake in self.stores():
            with self.subTest(store=name):
                self.assertEqual(store.names(), [])
                for p in ("a", "b", "c"):
                    store.append(p, [A], envelope=ENV)
                if fake:
                    fake.objects["results/reports/a/d/x.html"] = b""
                else:
                    (store.root / "reports").mkdir()
                self.assertEqual(store.names(), ["a", "b", "c"])

    def test_report_exists_other_errors_raise(self):
        store, fake = self.s3()
        fake.head_object = mock.Mock(
            side_effect=ClientError({"Error": {"Code": "403"}}, "HeadObject")
        )
        with self.assertRaises(JournalError):
            store.report_exists("reports/p/d/x.html")
        fake.head_object = mock.Mock(
            side_effect=EndpointConnectionError(endpoint_url="fake")
        )
        with self.assertRaises(JournalError):
            store.report_exists("reports/p/d/x.html")

    def test_list_failure(self):
        store, fake = self.s3()
        fake.get_paginator = mock.Mock(
            side_effect=EndpointConnectionError(endpoint_url="fake")
        )
        with self.assertRaises(JournalError) as cm:
            store.read("p")
        self.assertIn("s3://uske/results/p/", str(cm.exception))

    def test_get_failure(self):
        store, fake = self.s3()
        store.append("p", [A], envelope=ENV)
        fake.get_object = mock.Mock(
            side_effect=ClientError({"Error": {"Code": "403"}}, "GetObject")
        )
        with self.assertRaises(JournalError):
            store.read("p")

    def test_no_credentials(self):
        store, fake = self.s3()
        fake.get_paginator = mock.Mock(side_effect=NoCredentialsError())
        with self.assertRaises(JournalError) as cm:
            store.read("p")
        self.assertEqual(
            str(cm.exception),
            "set AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY and AWS_ENDPOINT_URL for an s3:// --results",
        )

    def test_dir_lock_file_is_not_a_journal(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = DirStore(tmp)
            store.append("p", [A], envelope=ENV)
            self.assertTrue((Path(tmp) / "p.jsonl.lock").exists())
            self.assertEqual(store.names(), ["p"])
            self.assertEqual(store.append("p", [B], envelope=ENV), (1, []))

    def test_a_bad_line_is_a_journal_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "fixture-standard.jsonl").write_text(dumps(A) + "\n{oops\n")
            for call in (
                lambda: DirStore(tmp).read("fixture-standard"),
                lambda: DirStore(tmp).append("fixture-standard", [B], envelope=ENV),
            ):
                with self.assertRaisesRegex(
                    JournalError, r"fixture-standard\.jsonl:2: "
                ):
                    call()
            code, err = self.run_cli(
                [
                    "pending",
                    "--playbooks",
                    str(PLAYBOOKS),
                    "--policy",
                    str(POLICY),
                    "--plan",
                    str(Path(tmp) / "plan.json"),
                    "--results",
                    tmp,
                ]
            )
            self.assertEqual(code, 1)
            self.assertRegex(err, r"^error: fixture-standard\.jsonl:2: ")
            self.assertNotIn("Traceback", err)

    def test_a_bad_segment_is_a_journal_error(self):
        store, fake = self.s3()
        fake.objects["results/p/1-a.jsonl"] = (dumps(A) + "\n{oops\n").encode()
        with self.assertRaisesRegex(JournalError, r"1-a\.jsonl:2: "):
            store.read("p")

    def test_an_invalid_endpoint_is_a_journal_error(self):
        with (
            mock.patch.dict(
                os.environ,
                {"AWS_ENDPOINT_URL": "not a url", "AWS_DEFAULT_REGION": "us-east-1"},
            ),
            self.assertRaises(JournalError),
        ):
            S3Store("s3://b/p")

    def test_a_policy_named_reports_is_reserved_on_s3(self):
        store, fake = self.s3()
        for call in (
            lambda: store.read("reports"),
            lambda: store.raw("reports"),
            lambda: store.append("reports", [A], envelope=ENV),
        ):
            with self.assertRaisesRegex(JournalError, "reserved"):
                call()
        self.assertEqual(fake.objects, {})

    def run_cli(self, argv):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            return cli.main(argv), err.getvalue()

    def test_open_store(self):
        self.assertIsInstance(open_store("some/dir"), DirStore)
        self.assertIsInstance(open_store("s3://b/p"), S3Store)

    def test_dir_store_missing_journal(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(DirStore(tmp).raw("none"), [])

    def test_default_client_is_built_without_network(self):
        env = {k: v for k, v in os.environ.items() if k != "AWS_PROFILE"}
        env["AWS_DEFAULT_REGION"] = "us-east-1"
        with mock.patch.dict(os.environ, env, clear=True):
            store = S3Store("s3://b/p/")
        self.assertEqual((store.bucket, store.prefix), ("b", "p"))


if __name__ == "__main__":
    unittest.main()
