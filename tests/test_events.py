"""Each journal line is a CloudEvent 1.0 (ADR-0033, spec journal-events)."""

from __future__ import annotations

import contextlib
import io
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import yaml

from tests.envelope import INSTANCE, dumps
from uske import cli, decisions, events, journal, policies

D1 = "sha256:" + "1" * 64
D2 = "sha256:" + "2" * 64
LINE = {
    "ts": "2026-12-19T10:00:00Z",
    "ref": "docker.io/library/redis:7",
    "digest": D1,
    "state": "quarantine",
    "ruleset": "r",
    "reason": "cve/critical",
    "run": "R",
}
OWNERS = ("group:default/team-a",)


def envelope(policy: str = "p", owners: tuple[str, ...] = OWNERS) -> events.Envelope:
    return events.Envelope(INSTANCE, policy, owners)


def policy_file(directory: Path, spec: dict, name: str = "p") -> Path:
    doc = {
        "apiVersion": "knock.io/v1alpha1",
        "kind": "MirrorPolicy",
        "metadata": {"name": name},
        "spec": spec,
    }
    path = directory / f"{name}.yaml"
    path.write_text(yaml.safe_dump(doc))
    return path


def call(*argv: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main(list(argv))
    return code, out.getvalue(), err.getvalue()


class Wrap(unittest.TestCase):
    def test_a_decision_line_becomes_a_cloudevent(self):
        event = envelope().wrap(LINE)
        self.assertEqual(list(event), list(events.ATTRIBUTES))
        self.assertEqual(event["specversion"], "1.0")
        self.assertEqual(
            event["type"], "io.github.sncfdevelopers.uske.decision.recorded"
        )
        self.assertEqual(event["source"], f"{INSTANCE}/policies/p")
        self.assertEqual((event["subject"], event["time"]), (D1, LINE["ts"]))
        self.assertEqual(event["datacontenttype"], "application/json")
        self.assertTrue(event["dataschema"].endswith("journal-data-v1.schema.json"))
        self.assertEqual(event["data"]["state"], "quarantine")
        self.assertEqual(event["data"]["owners"], list(OWNERS))
        self.assertNotIn("ts", event["data"])
        self.assertNotIn("digest", event["data"])

    def test_a_placement_line_has_its_own_type(self):
        event = envelope().wrap({**LINE, "placed": D2})
        self.assertEqual(
            event["type"], "io.github.sncfdevelopers.uske.placement.recorded"
        )
        self.assertEqual(event["data"]["state"], "quarantine")  # the type never says it

    def test_the_id_is_deterministic(self):
        first, again = envelope().wrap(LINE), envelope().wrap(dict(LINE))
        self.assertEqual(first["id"], again["id"])
        self.assertEqual(first["id"], events.event_id(first))
        self.assertRegex(first["id"], "^[0-9a-f]{64}$")
        for other in (
            envelope("q").wrap(LINE),
            envelope().wrap({**LINE, "state": "inconclusive"}),
            envelope().wrap({**LINE, "digest": D2}),
            events.Envelope("https://other.example", "p", OWNERS).wrap(LINE),
        ):
            self.assertNotEqual(other["id"], first["id"])

    def test_unwrap_gives_back_the_flat_line_without_owners(self):
        hand = {**LINE, "ts_origin": "2026-12-01T00:00:00Z", "arbitration": {"by": "x"}}
        self.assertEqual(events.unwrap(envelope().wrap(hand)), hand)

    def test_unwrap_refuses_what_is_no_event_of_uske(self):
        good = envelope().wrap(LINE)
        bad = {
            "not an object": [],
            "a flat line": LINE,
            "another specversion": {**good, "specversion": "0.3"},
            "another type": {**good, "type": "com.example.thing"},
            "an empty subject": {**good, "subject": ""},
            "data not an object": {**good, "data": "x"},
            "data with ts": {**good, "data": {**good["data"], "ts": "x"}},
        }
        for case, value in bad.items():
            with self.subTest(case), self.assertRaises(events.EventError):
                events.unwrap(value)


class Instance(unittest.TestCase):
    def test_an_absolute_uri_is_kept(self):
        for uri in ("https://github.com/acme/policies", "urn:uske:kind"):
            self.assertEqual(events.check_instance(uri), uri)

    def test_anything_else_is_refused(self):
        for uri in (
            None,
            "",
            "uske",
            "/a/b",
            "https://x/",
            "https://x?a=1",
            "https://x#f",
        ):
            with self.subTest(uri), self.assertRaises(events.EventError):
                events.check_instance(uri)


class Owners(unittest.TestCase):
    def test_an_import_inherits_or_replaces_the_default_owners(self):
        with tempfile.TemporaryDirectory() as tmp:
            spec = {
                "defaults": {"owners": ["group:default/platform"]},
                "imports": [
                    {"name": "a"},
                    {
                        "name": "b",
                        "owners": ["group:default/b", "group:default/platform"],
                    },
                    {"name": "c", "owners": []},
                ],
            }
            policy = policies.load(policy_file(Path(tmp), spec))
            self.assertEqual(
                policies.owners(policy), ["group:default/platform", "group:default/b"]
            )

    def test_no_owners_anywhere(self):
        with tempfile.TemporaryDirectory() as tmp:
            policy = policies.load(policy_file(Path(tmp), {"imports": [{"name": "a"}]}))
            self.assertEqual(policies.owners(policy), [])


class Record(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.policy = policy_file(
            self.tmp,
            {"imports": [{"name": "a", "owners": ["group:default/team-a"]}]},
        )
        self.lines = self.tmp / "in.json"
        self.lines.write_text(json.dumps([LINE]))
        self.results = self.tmp / "results"

    def record(self, *extra: str) -> tuple[int, str, str]:
        return call(
            "record", "--policy", str(self.policy), "--results", str(self.results),
            "--lines", str(self.lines), *extra,
        )  # fmt: skip

    def test_record_writes_one_event_per_line_with_the_policy_owners(self):
        code, _, err = self.record("--instance", "https://uske.acme.example")
        self.assertEqual(code, 0, err)
        [text] = (self.results / "p.jsonl").read_text().splitlines()
        event = json.loads(text)
        self.assertEqual(event["source"], "https://uske.acme.example/policies/p")
        self.assertEqual(event["data"]["owners"], ["group:default/team-a"])
        self.assertEqual(event["id"], events.event_id(event))

    def test_the_instance_comes_from_the_environment(self):
        self.assertEqual(self.record()[0], 0)
        event = json.loads((self.results / "p.jsonl").read_text())
        self.assertEqual(event["source"], f"{INSTANCE}/policies/p")

    def test_without_an_instance_nothing_is_written(self):
        with mock.patch.dict("os.environ", {"USKE_INSTANCE": ""}):
            code, _, err = self.record()
        self.assertEqual(code, 1)
        self.assertIn("USKE_INSTANCE", err)
        self.assertFalse((self.results / "p.jsonl").exists())

    def test_a_flat_line_in_the_journal_is_refused(self):
        self.results.mkdir()
        (self.results / "p.jsonl").write_text(json.dumps(LINE) + "\n")
        code, _, err = self.record()
        self.assertEqual(code, 1)
        self.assertIn("p.jsonl:1: not a CloudEvent", err)
        with self.assertRaisesRegex(decisions.JournalError, "not a CloudEvent"):
            decisions.load(self.results)

    def test_decisions_shows_the_flat_line(self):
        self.results.mkdir()
        (self.results / "p.jsonl").write_text(dumps(LINE) + "\n")
        [found], _ = decisions.load(self.results)
        self.assertEqual(found, {"policy": "p", **LINE})


class Import(unittest.TestCase):
    def test_a_line_written_by_hand_is_wrapped_by_the_import(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "policies").mkdir()
            policy_file(
                root / "policies",
                {"imports": [{"name": "a", "owners": ["group:default/team-a"]}]},
            )
            hand = {**LINE, "state": "abandoned", "arbitration": {"by": "cao"}}
            (root / "policies" / "p.journal.jsonl").write_text(json.dumps(hand) + "\n")
            code, _, err = call(
                "import", "--policies", str(root / "policies"),
                "--results", str(root / "results"), "--run", "I",
            )  # fmt: skip
            self.assertEqual(code, 0, err)
            event = json.loads((root / "results" / "p.jsonl").read_text())
            self.assertEqual(event["type"], events.DECISION)
            self.assertEqual(event["data"]["ts_origin"], LINE["ts"])
            self.assertEqual(event["data"]["owners"], ["group:default/team-a"])
            [line] = journal.open_store(root / "results").read("p")
            self.assertEqual(line["arbitration"], {"by": "cao"})


class Schema(unittest.TestCase):
    def test_the_published_schema_is_the_model_s(self):
        root = Path(__file__).parents[1]
        path = root / "docs/reference/schemas/journal-data-v1.schema.json"
        self.assertTrue(events.DATASCHEMA.endswith(str(path.relative_to(root))))
        self.assertEqual(
            json.loads(path.read_text()),
            events.schema(),
            "run: uv run python -m uske.events > " + str(path.relative_to(root)),
        )

    def test_data_is_checked_against_the_model(self):
        good = envelope().wrap(LINE)
        bad = {
            "repairable not a boolean": {**good["data"], "repairable": "true"},
            "no owners": {k: v for k, v in good["data"].items() if k != "owners"},
            "an empty state": {**good["data"], "state": ""},
            "a null ref": {**good["data"], "ref": None},
        }
        for case, data in bad.items():
            with self.subTest(case), self.assertRaisesRegex(events.EventError, "^data"):
                events.unwrap({**good, "data": data})

    def test_a_time_out_of_format_is_refused(self):
        good = envelope().wrap(LINE)
        with self.assertRaisesRegex(events.EventError, "^time"):
            events.unwrap({**good, "time": "2026-12-19T10:00:00+01:00"})
