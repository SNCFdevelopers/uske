"""The two journal stores read and write the same lines; the S3 one only adds immutable segments."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests.fakes.s3 import FakeS3
from uske.journal import DirStore, JournalError, S3Store, open_store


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
                self.assertEqual(store.append("p", [A]), (1, []))
                self.assertEqual(store.append("p", [B]), (1, []))
                self.assertEqual([x["digest"] for x in store.read("p")], ["A", "B"])
                self.assertEqual(len(store.raw("p")), 2)

    def test_two_writes_two_segments(self):
        store, fake = self.s3()
        store.append("p", [A])
        (first,) = fake.objects
        before = fake.objects[first]
        times = iter([mock.Mock(strftime=lambda f: "20261114T050000000000Z")] * 2)
        with mock.patch("uske.journal.datetime") as dt:
            dt.now.side_effect = lambda tz=None: next(times)
            store.append("p", [B])
        keys = sorted(fake.objects)
        self.assertEqual(len(keys), 2)
        self.assertTrue(all(k.startswith("results/p/") for k in keys))
        self.assertEqual(fake.objects[first], before)
        self.assertEqual({x["digest"] for x in store.read("p")}, {"A", "B"})

    def test_segments_read_in_key_order(self):
        store, fake = self.s3()
        fake.objects["results/p/2-b.jsonl"] = b'{"digest": "B"}\n'
        fake.objects["results/p/1-a.jsonl"] = b'{"digest": "A"}\r\n\n'
        self.assertEqual([x["digest"] for x in store.read("p")], ["A", "B"])

    def test_replay_writes_nothing(self):
        for name, store, fake in self.stores():
            with self.subTest(store=name):
                store.append("p", [A])
                count = len(fake.objects) if fake else None
                self.assertEqual(store.append("p", [A]), (0, []))
                if fake:
                    self.assertEqual(len(fake.objects), count)

    def test_refused_write(self):
        store, fake = self.s3()
        fake.fail_puts = True
        with self.assertRaises(JournalError):
            store.append("p", [A])

    def test_unversioned_bucket(self):
        store, fake = self.s3()
        fake.versioning = "Suspended"
        with tempfile.NamedTemporaryFile() as src:
            for call in (
                lambda: store.append("p", [A]),
                lambda: store.put_report("reports/p/d/x.html", Path(src.name)),
            ):
                with self.assertRaises(JournalError) as cm:
                    call()
                self.assertIn("uske", str(cm.exception))
                self.assertIn("versioning", str(cm.exception))
        self.assertEqual(fake.objects, {})

    def test_versioning_unreadable(self):
        store, fake = self.s3()
        fake.get_bucket_versioning = mock.Mock(side_effect=RuntimeError("denied"))
        with self.assertRaises(JournalError):
            store.append("p", [A])

    def test_report_never_rewritten(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "src.html"
            src.write_text("<html/>")
            for name, store, _ in self.stores():
                with self.subTest(store=name):
                    rel = "reports/p/d/x.html"
                    self.assertFalse(store.report_exists(rel))
                    store.put_report(rel, src)
                    self.assertTrue(store.report_exists(rel))
                    with self.assertRaises(
                        JournalError if name == "s3" else FileExistsError
                    ):
                        store.put_report(rel, src)

    def test_names_skip_reports(self):
        for name, store, fake in self.stores():
            with self.subTest(store=name):
                self.assertEqual(store.names(), [])
                for p in ("a", "b", "c"):
                    store.append(p, [A])
                if fake:
                    fake.objects["results/reports/a/d/x.html"] = b""
                else:
                    (store.root / "reports").mkdir()
                self.assertEqual(store.names(), ["a", "b", "c"])

    def test_open_store(self):
        self.assertIsInstance(open_store("some/dir"), DirStore)
        self.assertIsInstance(open_store("s3://b/p"), S3Store)

    def test_dir_store_missing_journal(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(DirStore(tmp).raw("none"), [])

    def test_default_client_is_built_without_network(self):
        store = S3Store("s3://b/p/")
        self.assertEqual((store.bucket, store.prefix), ("b", "p"))


if __name__ == "__main__":
    unittest.main()
