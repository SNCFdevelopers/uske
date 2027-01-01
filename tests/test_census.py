"""The census without a network: Harbor and the usage oracle are replaced."""

from __future__ import annotations

import base64
import contextlib
import http.server
import io
import json
import os
import tempfile
import threading
import unittest
import urllib.parse
from datetime import UTC, datetime
from pathlib import Path
from typing import ClassVar
from unittest import mock

from uske import census, cli, events
from uske.census import CensusError

D1 = "sha256:" + "1" * 64
D2 = "sha256:" + "2" * 64
D3 = "sha256:" + "3" * 64
NOW = datetime(2026, 9, 20, 12, 0, tzinfo=UTC)


def artifact(
    digest: str, repository: str, *, stamped: bool = False, tags=("v1",)
) -> dict:
    return {
        "project": repository.split("/")[0],
        "repository": repository,
        "digest": digest,
        "tags": list(tags),
        "annotations": {census.STAMP_KEY: "pilot"} if stamped else {},
    }


class FakeHarbor:
    """Harbor's three listings, with the shapes its API really returns."""

    def __init__(self, tree: dict):
        self.tree = tree  # {"project": {"repo": [raw artifact, ...]}}

    def authenticate(self):
        pass

    def projects(self):
        return list(self.tree)

    def repositories(self, project):
        return list(self.tree[project])

    def artifacts(self, project, repository):
        return self.tree[project][repository]


def raw(digest, *, stamped=False, tags=("v1",)):
    return {
        "digest": digest,
        "tags": [{"name": t} for t in tags],
        "annotations": {census.STAMP_KEY: "pilot"} if stamped else {},
    }


class Walk(unittest.TestCase):
    def test_flattens_projects_repositories_artifacts(self):
        harbor = FakeHarbor(
            {"hub": {"redis": [raw(D1, stamped=True)], "nginx": [raw(D2)]}}
        )
        fleet = census.walk(harbor)
        self.assertEqual([a["repository"] for a in fleet], ["hub/redis", "hub/nginx"])
        self.assertEqual(fleet[0]["annotations"], {census.STAMP_KEY: "pilot"})
        self.assertEqual(fleet[1]["tags"], ["v1"])

    def test_restricts_to_the_given_projects(self):
        harbor = FakeHarbor({"hub": {"redis": [raw(D1)]}, "helios": {"app": [raw(D2)]}})
        self.assertEqual([a["digest"] for a in census.walk(harbor, ["helios"])], [D2])

    def test_skips_the_given_projects(self):
        harbor = FakeHarbor(
            {"transit": {"app": [raw(D1)]}, "helios": {"app": [raw(D2)]}}
        )
        self.assertEqual(
            [a["digest"] for a in census.walk(harbor, skip=["transit"])], [D2]
        )

    def test_drops_an_artifact_without_a_digest(self):
        harbor = FakeHarbor({"hub": {"redis": [{"tags": []}, raw(D1)]}})
        self.assertEqual([a["digest"] for a in census.walk(harbor)], [D1])


class StubHarbor(http.server.BaseHTTPRequestHandler):
    """Harbor's HTTP behaviour as a real v2.14 shows it (2026-12-19), not its listings' shapes:
    the wrong or missing credentials served as anonymous, a repository name escaped twice."""

    password = "secret"
    tree: ClassVar[dict] = {
        "public": {"public": True, "repos": {"redis": 1}},
        "private": {"public": False, "repos": {"team/app": 1, "many": 101}},
    }

    def log_message(self, *args):
        pass

    def _send(self, status, body=None):
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        if body is not None:
            self.wfile.write(json.dumps(body).encode())

    def do_GET(self):
        url = urllib.parse.urlsplit(self.path)
        query = urllib.parse.parse_qs(url.query)
        page, size = (
            int(query.get("page", ["1"])[0]),
            int(query.get("page_size", ["10"])[0]),
        )
        expected = (
            "Basic " + base64.b64encode(f"admin:{self.password}".encode()).decode()
        )
        signed_in = self.headers.get("Authorization") == expected
        # Harbor's router decodes the path once before splitting it: `team%2Fapp` becomes two
        # segments and misses; `team%252Fapp` stays one, which Harbor decodes again.
        parts = urllib.parse.unquote(url.path).removeprefix("/api/v2.0/").split("/")
        visible = {n: p for n, p in self.tree.items() if signed_in or p["public"]}
        if parts == ["users", "current", "permissions"]:
            return self._send(200 if signed_in else 401, [])
        if parts == ["projects"]:
            return self._send(200, [{"name": n} for n in visible])
        if len(parts) == 3 and parts[2] == "repositories" and parts[1] in visible:
            names = [f"{parts[1]}/{r}" for r in visible[parts[1]]["repos"]]
            return self._send(200, [{"name": n} for n in names])
        if len(parts) == 5 and parts[1] in visible:
            repository = urllib.parse.unquote(parts[3])
            count = visible[parts[1]]["repos"].get(repository)
            if count is None:
                return self._send(404, {"errors": [{"code": "NOT_FOUND"}]})
            every = [raw(f"sha256:{i:064x}") for i in range(count)]
            return self._send(200, every[(page - 1) * size : page * size])
        return self._send(404, {"errors": [{"code": "NOT_FOUND"}]})


class HarborApi(unittest.TestCase):
    """The client itself, against a local stub with Harbor's real HTTP habits."""

    def setUp(self):
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), StubHarbor)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.url = f"http://127.0.0.1:{server.server_port}"
        self.enterContext(mock.patch.dict(os.environ, {"NO_PROXY": "127.0.0.1"}))

    def test_private_projects_and_nested_repositories_are_counted(self):
        fleet = census.walk(census.Harbor(self.url, "admin", "secret"))
        counts = {}
        for a in fleet:
            counts[a["repository"]] = counts.get(a["repository"], 0) + 1
        self.assertEqual(
            counts, {"public/redis": 1, "private/team/app": 1, "private/many": 101}
        )

    def test_credentials_harbor_refuses_stop_the_census(self):
        """Harbor would serve the public projects alone: a smaller count, and no error."""
        with self.assertRaisesRegex(CensusError, "anonymous"):
            census.walk(census.Harbor(self.url, "admin", "wrong"))


class Suspects(unittest.TestCase):
    def test_stamped_images_came_through_the_door(self):
        fleet = [artifact(D1, "hub/redis", stamped=True), artifact(D2, "helios/app")]
        self.assertEqual([a["digest"] for a in census.suspects(fleet)], [D2])

    def test_the_existing_chain_bypassed_nothing(self):
        fleet = [artifact(D1, "hub/redis"), artifact(D2, "helios/app")]
        kept = census.suspects(fleet, {"hub/redis"})
        self.assertEqual([a["digest"] for a in kept], [D2])


def stamped(digest, *, policy="redis", source=D3, created="2026-09-10T08:00:05+00:00"):
    image = artifact(digest, "hub/redis")
    image["annotations"] = {
        census.STAMP_KEY: policy,
        census.IMPORT_KEY: "main",
        census.VARIANT_KEY: "default",
        census.SOURCE_KEY: source,
        **({census.CREATED_KEY: created} if created else {}),
    }
    return image


def line(digest, state="direct-placement", ts="2026-09-01T00:00:00Z", **keys):
    return {"ts": ts, "digest": digest, "state": state, **keys}


class Unrecorded(unittest.TestCase):
    """The stamped images against the journal of the policy their stamp names."""

    def split(self, fleet, lines):
        missing, undetermined = census.unrecorded(fleet, lambda policy: lines)
        return [a["digest"] for a in missing], [
            (a["digest"], why) for a, why in undetermined
        ]

    def test_a_stamped_image_the_journal_does_not_know_is_apart_from_the_unstamped(
        self,
    ):
        # D3, its source, was even judged: a verdict is not a placement
        fleet = [stamped(D1), artifact(D2, "helios/app")]
        self.assertEqual(self.split(fleet, [line(D3, "rejected")]), ([D1], []))
        self.assertEqual([a["digest"] for a in census.suspects(fleet)], [D2])

    def test_a_placement_line_clears_the_digest_it_records(self):
        self.assertEqual(
            self.split([stamped(D1)], [line(D3), line(D3, placed=D1)]), ([], [])
        )

    def test_an_exception_clears_the_image_and_what_is_made_from_its_source(self):
        for digest in (D1, D3):
            with self.subTest(digest=digest):
                lines = [line(digest, census.EXCEPTION)]
                self.assertEqual(self.split([stamped(D1)], lines), ([], []))

    def test_an_image_older_than_the_journal_is_undetermined(self):
        lines = [line(D3, ts="2026-09-10T08:00:06Z")]
        missing, undetermined = self.split([stamped(D1)], lines)
        self.assertEqual(missing, [])
        self.assertIn("before the journal of redis began", undetermined[0][1])

    def test_an_older_image_the_journal_records_is_settled(self):
        """A rebuild held in transit is stamped before it is promoted."""
        lines = [line(D3, placed=D1, ts="2026-09-10T08:00:06Z")]
        self.assertEqual(self.split([stamped(D1)], lines), ([], []))

    def test_an_unreadable_date_is_undetermined(self):
        for created in (None, "yesterday", "2026-09-10T08:00:05"):
            with self.subTest(created=created):
                missing, undetermined = self.split(
                    [stamped(D1, created=created)], [line(D3)]
                )
                self.assertEqual((missing, len(undetermined)), ([], 1))

    def test_an_empty_journal_is_undetermined(self):
        missing, undetermined = self.split([stamped(D1)], [])
        self.assertEqual((missing, len(undetermined)), ([], 1))

    def test_an_unreadable_journal_only_silences_its_own_policy(self):
        def read(policy):
            if policy == "nginx":
                raise CensusError("nginx.jsonl:1: Expecting value")
            return [line(D3)]

        missing, undetermined = census.unrecorded(
            [stamped(D1), stamped(D2, policy="nginx")], read
        )
        self.assertEqual([a["digest"] for a in missing], [D1])
        self.assertEqual(
            [(a["digest"], why) for a, why in undetermined],
            [(D2, "nginx.jsonl:1: Expecting value")],
        )


class InService(unittest.TestCase):
    def test_splits_seen_from_unseen(self):
        answers = {
            D1: {"last_seen": "2026-09-19T08:00:00Z", "detail": "cluster prod-eu"},
            D2: {"last_seen": None},
        }
        seen, unseen, unknown = census.in_service(
            [artifact(D1, "helios/app"), artifact(D2, "boree/old")],
            lambda q: answers[q["digest"]],
            now=NOW,
        )
        self.assertEqual([a["digest"] for a in seen], [D1])
        self.assertEqual(seen[0]["detail"], "cluster prod-eu")
        self.assertEqual([a["digest"] for a in unseen], [D2])
        self.assertEqual(unknown, [])

    def test_the_window_becomes_the_since_the_oracle_receives(self):
        captured = {}

        def ask(query):
            captured.update(query)
            return {"last_seen": None}

        census.in_service([artifact(D1, "helios/app")], ask, idle_days=15, now=NOW)
        self.assertEqual(captured["since"], "2026-09-05T12:00:00+00:00")
        self.assertEqual(captured["digest"], D1)
        self.assertEqual(captured["image_ref"], "helios/app:v1")

    def test_the_oracle_receives_the_identity_the_stamp_carries(self):
        queries = []

        def ask(query):
            queries.append(query["identity"])
            return {"last_seen": None}

        census.in_service([stamped(D1), artifact(D2, "helios/app")], ask, now=NOW)
        self.assertEqual(
            queries,
            [
                {"policy": "redis", "import": "main", "variant": "default"},
                {"policy": None, "import": None, "variant": None},
            ],
        )

    def test_an_untagged_artifact_still_gets_a_readable_ref(self):
        captured = {}

        def ask(query):
            captured.update(query)
            return {"last_seen": None}

        census.in_service([artifact(D1, "helios/app", tags=())], ask, now=NOW)
        self.assertEqual(captured["image_ref"], "helios/app:<untagged>")

    def test_a_failing_oracle_is_unknown_never_unseen(self):
        """The inverse of knock purge's fail-closed: silence must not shrink the count."""

        def ask(query):
            raise census.CensusError("boom")

        seen, unseen, unknown = census.in_service(
            [artifact(D1, "helios/app")], ask, now=NOW
        )
        self.assertEqual((seen, unseen), ([], []))
        self.assertEqual(unknown[0]["digest"], D1)
        self.assertIn("boom", unknown[0]["reason"])

    def test_a_malformed_timestamp_is_unknown_not_unseen(self):
        seen, unseen, unknown = census.in_service(
            [artifact(D1, "helios/app")], lambda q: {"last_seen": "yesterday"}, now=NOW
        )
        self.assertEqual((seen, unseen), ([], []))
        self.assertEqual(len(unknown), 1)


class Report(unittest.TestCase):
    def test_without_an_oracle_the_in_service_question_stays_open(self):
        fleet = [artifact(D1, "hub/redis", stamped=True), artifact(D2, "helios/app")]
        out = census.report(
            fleet, census.suspects(fleet), None, known_repositories={"x/y"}
        )
        self.assertEqual(out["bypass_stored"], 1)
        self.assertIsNone(out["bypass_in_service"])

    def test_counts_and_bounds(self):
        fleet = [
            artifact(D1, "hub/redis", stamped=True),
            artifact(D2, "helios/app"),
            artifact(D3, "boree/app"),
        ]
        suspect = census.suspects(fleet)
        split = ([artifact(D2, "helios/app")], [], [artifact(D3, "boree/app")])
        out = census.report(fleet, suspect, split)
        self.assertEqual(out["fleet"], 3)
        self.assertEqual(out["bypass_in_service"], 1)
        self.assertEqual(out["unknown"], 1)
        self.assertEqual(out["bound"], {"low": 1, "high": 2})
        self.assertEqual(out["rate_in_service"], round(1 / 3, 4))
        self.assertTrue(any("unanswered" in c for c in out["caveats"]))

    def test_a_missing_existing_chain_list_makes_the_number_an_upper_bound(self):
        fleet = [artifact(D1, "hub/redis")]
        out = census.report(fleet, census.suspects(fleet), None)
        self.assertTrue(any("upper bound" in c for c in out["caveats"]))

    def test_a_fleet_with_no_stamp_at_all_is_called_out(self):
        """Harbor not returning annotations would read as a 100 % bypass: say so, loudly."""
        fleet = [artifact(D1, "hub/redis"), artifact(D2, "hub/nginx")]
        out = census.report(
            fleet, census.suspects(fleet), None, known_repositories={"x/y"}
        )
        self.assertTrue(any("not one artifact" in c for c in out["caveats"]))

    def test_the_unrecorded_images_are_a_count_of_their_own(self):
        fleet = [stamped(D1), stamped(D2), artifact(D3, "helios/app")]
        out = census.report(
            fleet,
            census.suspects(fleet),
            ([], fleet[2:], []),
            compared=(fleet[:2], [(fleet[0], "why"), (fleet[1], "why")]),
            unrecorded_split=(fleet[:1], [], fleet[1:2]),
        )
        self.assertEqual((out["bypass_stored"], out["bypass_in_service"]), (1, 0))
        self.assertEqual(
            out["unrecorded"],
            {
                "stored": 2,
                "in_service": 1,
                "not_in_service": 0,
                "unknown": 1,
                "bound": {"low": 1, "high": 2},
            },
        )
        self.assertEqual(out["undetermined"], 2)
        self.assertEqual(sum(c.endswith(": why") for c in out["caveats"]), 1)
        self.assertTrue(any("1 of 2 unrecorded" in c for c in out["caveats"]))


class CommandOracle(unittest.TestCase):
    """The command contract, exactly as KNOCK_USAGE_ORACLE_CMD speaks it."""

    def test_reads_stdin_and_returns_the_answer(self):
        ask = census.command_oracle(
            'python3 -c "import sys,json;'
            "json.load(sys.stdin);print(json.dumps({'last_seen':'2026-09-19T08:00:00Z'}))\""
        )
        self.assertEqual(ask({"digest": D1})["last_seen"], "2026-09-19T08:00:00Z")

    def test_a_non_zero_exit_raises(self):
        ask = census.command_oracle('python3 -c "import sys;sys.exit(3)"')
        with self.assertRaises(census.CensusError):
            ask({"digest": D1})

    def test_unreadable_stdout_raises(self):
        ask = census.command_oracle("python3 -c \"print('not json')\"")
        with self.assertRaises(census.CensusError):
            ask({"digest": D1})

    def test_an_empty_command_is_refused(self):
        with self.assertRaises(census.CensusError):
            census.command_oracle("   ")


class Cli(unittest.TestCase):
    """The wiring: environment, the existing-chain file, and what lands on stdout."""

    ENV: ClassVar[dict[str, str]] = {
        "HARBOR_URL": "https://harbor.example",
        "HARBOR_USER": "u",
        "HARBOR_PASSWORD": "p",
    }

    def run_census(self, *argv, tree=None):
        tree = tree or {
            "hub": {"redis": [raw(D1, stamped=True)]},
            "helios": {"app": [raw(D2)]},
        }
        out = io.StringIO()
        with (
            mock.patch.dict(os.environ, self.ENV, clear=False),
            mock.patch.object(census, "Harbor", lambda *a: FakeHarbor(tree)),
            contextlib.redirect_stdout(out),
            contextlib.redirect_stderr(io.StringIO()),
        ):
            code = cli.main(["census", *argv])
        return code, json.loads(out.getvalue())

    def test_without_an_oracle_reports_the_stored_bypass(self):
        code, result = self.run_census()
        self.assertEqual(code, 0)
        self.assertEqual((result["fleet"], result["bypass_stored"]), (2, 1))
        self.assertIsNone(result["bypass_in_service"])

    def test_a_skipped_project_is_out_of_the_fleet(self):
        _, result = self.run_census("--skip-project", "helios")
        self.assertEqual((result["fleet"], result["suspect"]), (1, 0))

    def test_the_existing_chain_file_ignores_blanks_and_comments(self):
        with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as handle:
            handle.write("# the hub2hub repositories\n\nhelios/app\n")
            path = handle.name
        self.addCleanup(os.unlink, path)
        _, result = self.run_census("--known-repositories", path)
        self.assertEqual(result["suspect"], 0)
        self.assertFalse(any("upper bound" in c for c in result["caveats"]))

    def test_without_a_journal_the_unrecorded_question_stays_open(self):
        _, result = self.run_census()
        self.assertIsNone(result["unrecorded"])
        self.assertIsNone(result["undetermined"])
        self.assertTrue(any("--results" in c for c in result["caveats"]))

    def test_the_stamped_images_are_compared_with_the_journals(self):
        """One placed, one not, one without a journal, one whose journal is unreadable."""
        d4 = "sha256:" + "4" * 64

        def image(digest, policy):
            return {
                **raw(digest),
                "annotations": stamped(digest, policy=policy)["annotations"],
            }

        tree = {
            "hub": {
                "redis": [image(D1, "redis"), image(D2, "redis")],
                "nginx": [image(D3, "nginx"), image(d4, "broken")],
            }
        }
        oracle = (
            'python3 -c "import sys,json;json.load(sys.stdin);'
            "print(json.dumps({'last_seen':'2026-09-19T08:00:00Z'}))\""
        )
        with tempfile.TemporaryDirectory() as directory:
            wrap = events.Envelope("urn:uske:test", "redis", ()).wrap
            Path(directory, "redis.jsonl").write_text(
                json.dumps(wrap(line("sha256:" + "5" * 64, placed=D1))) + "\n"
            )
            Path(directory, "broken.jsonl").write_text("{\n")
            out = os.path.join(directory, "suspects.json")
            code, result = self.run_census(
                "--results",
                directory,
                "--oracle-cmd",
                oracle,
                "--suspects-out",
                out,
                tree=tree,
            )
            written = json.loads(Path(out).read_text())
        self.assertEqual(code, 0)
        self.assertEqual(result["bypass_stored"], 0)
        self.assertEqual(result["unrecorded"]["stored"], 1)
        self.assertEqual(result["unrecorded"]["in_service"], 1)
        self.assertEqual(result["undetermined"], 2)
        self.assertEqual(
            [(a["digest"], a["bypass"]) for a in written], [(D2, "unrecorded")]
        )
        caveats = " ".join(result["caveats"])
        self.assertIn("no journal for policy 'nginx'", caveats)
        self.assertIn("broken.jsonl:1", caveats)

    def test_missing_credentials_fail_before_touching_the_registry(self):
        with (
            mock.patch.dict(os.environ, {}, clear=True),
            contextlib.redirect_stderr(io.StringIO()),
        ):
            self.assertEqual(cli.main(["census"]), 1)

    def test_the_suspects_are_written_out_to_name_the_teams(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "suspects.json")
            self.run_census("--suspects-out", path)
            written = json.loads(Path(path).read_text())
        self.assertEqual([a["repository"] for a in written], ["helios/app"])


if __name__ == "__main__":
    unittest.main()
