"""The GitHub Issues adapter: one issue per owner and policy, kept from the events alone."""

from __future__ import annotations

import contextlib
import io
import json
import re
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path
from unittest import mock

from tests.envelope import INSTANCE
from uske import cli, events, github_issues, receive
from uske.github_issues import AdapterError, Config, GitHubIssues, Tracked
from uske.journal import DirStore
from uske.outcomes import missing_arbitration

TEAM_A, TEAM_B = "group:default/team-a", "group:default/team-b"
CONFIG = Config(
    default_repository="acme/policies",
    repositories={TEAM_A: "acme/team-a"},
    reports_url="https://example.test/blob/journal/",
)


def event(digest, ts, state="rejected", owners=(TEAM_A,), policy="redis-7", **data):
    line = {
        "ts": ts,
        "ref": f"docker.io/library/redis@{digest}",
        "digest": digest,
        "state": state,
        "ruleset": "x",
        "reason": "cve/critical",
        "report": f"reports/{policy}/{digest}/regis.json",
        **data,
    }
    return events.Envelope(INSTANCE, policy, tuple(owners)).wrap(line)


class FakeGitHub:
    """The four calls the adapter makes, on issues kept in memory."""

    def __init__(self):
        self.lag = False  # the list misses what was written: GitHub's list lags a write
        self.issues: dict[str, list[dict]] = {}
        self.calls: list[tuple[str, str]] = []
        self.fail = False

    def __call__(self, method, path, payload):
        self.calls.append((method, path))
        if self.fail:
            raise AdapterError("GitHub: HTTP 502")
        repo = "/".join(path.split("/")[2:4])
        issues = self.issues.setdefault(repo, [])
        if method == "GET":
            page = int(re.search(r"[?&]page=(\d+)", path).group(1))
            label = re.search(r"labels=([^&]+)", path).group(1)
            mine = [i for i in issues if label in i["labels"] and not self.lag]
            return mine[(page - 1) * 100 : page * 100]
        if method == "POST":
            made = {"number": len(issues) + 1, "state": "open", **payload}
            issues.append(made)
            return made
        number = int(path.rsplit("/", 1)[1])
        issue = next(i for i in issues if i["number"] == number)
        issue.update(payload)
        return issue

    def only(self, repo):
        [issue] = self.issues[repo]
        return issue


class AdapterTest(unittest.TestCase):
    def setUp(self):
        self.gh = FakeGitHub()
        self.adapter = GitHubIssues(CONFIG, self.gh)

    def test_opens_one_issue_per_owner_and_policy(self):
        changes = self.adapter.apply(
            [
                event("sha256:a", "2026-12-19T10:00:00Z", owners=(TEAM_A, TEAM_B)),
                event("sha256:b", "2026-12-19T10:01:00Z", owners=(TEAM_A, TEAM_B)),
            ]
        )
        self.assertEqual(
            changes,
            [
                {"repository": "acme/team-a", "issue": 1, "action": "opened"},
                {"repository": "acme/policies", "issue": 1, "action": "opened"},
            ],
        )
        issue = self.gh.only("acme/team-a")
        self.assertEqual(
            issue["title"], f"uske: 2 images blocked for {TEAM_A}, policy redis-7"
        )
        self.assertEqual(issue["labels"], ["uske"])
        self.assertIn(
            "| `docker.io/library/redis@sha256:a` | `sha256:a` | rejected |",
            issue["body"],
        )
        self.assertIn(
            "[report](https://example.test/blob/journal/reports/redis-7/sha256:a/regis.json)",
            issue["body"],
        )
        self.assertIn('"reason": "uske/reopened"', issue["body"])
        [exception] = [
            json.loads(x) for x in issue["body"].splitlines() if x.startswith("{")
            and "placed-by-exception" in x
        ]  # fmt: skip
        self.assertEqual(missing_arbitration(exception), [])
        self.assertIn(TEAM_B, self.gh.only("acme/policies")["title"])

    def test_updates_then_closes_then_reopens(self):
        self.adapter.apply([event("sha256:a", "2026-12-19T10:00:00Z")])
        self.adapter.apply([event("sha256:b", "2026-12-19T10:01:00Z")])
        issue = self.gh.only("acme/team-a")
        self.assertIn("2 images", issue["title"])
        changes = self.adapter.apply(
            [
                event("sha256:a", "2026-12-19T11:00:00Z", "placed-by-exception"),
                event(
                    "sha256:b",
                    "2026-12-19T11:00:00Z",
                    "direct-placement",
                    placed="sha256:p",
                ),
            ]
        )
        self.assertEqual(
            changes, [{"repository": "acme/team-a", "issue": 1, "action": "closed"}]
        )
        self.assertEqual(
            (issue["state"], issue["state_reason"]), ("closed", "completed")
        )
        self.assertIn("No image is left.", issue["body"])
        changes = self.adapter.apply([event("sha256:a", "2026-12-19T12:00:00Z")])
        self.assertEqual(changes[0]["action"], "reopened")
        self.assertEqual(issue["state"], "open")
        self.assertEqual(len(self.gh.issues["acme/team-a"]), 1)

    def test_a_placed_image_now_refused_is_to_replace(self):
        for state in ("rejected", "remediation-required"):
            with self.subTest(state):
                self.setUp()
                self.adapter.apply(
                    [event("sha256:a", "2026-12-19T10:00:00Z", state, standing=True)]
                )
                issue = self.gh.only("acme/team-a")
                self.assertIn("### Replace an image already placed", issue["body"])
                # the verdict signed for that decision changes nothing
                self.adapter.apply(
                    [
                        event(
                            "sha256:a", "2026-12-19T10:00:01Z", state, signed="sha256:p"
                        )
                    ]
                )
                self.assertEqual(issue["state"], "open")

    def test_a_placed_image_nobody_could_judge_again_goes_to_the_operators(self):
        """At once: a replay writes the line once, a streak would never form."""
        self.adapter.apply(
            [
                event(
                    "sha256:a", "2026-12-19T10:00:00Z", "inconclusive",
                    reason="uske/report-missing", standing=True,
                )
            ]
        )  # fmt: skip
        issue = self.gh.only("acme/policies")
        self.assertIn("### Analyze a placed image again", issue["body"])
        self.assertNotIn("acme/team-a", [r for r, i in self.gh.issues.items() if i])

    def test_an_altered_report_goes_to_the_operators_at_once(self):
        """The next screening judges the image again: a streak would never form."""
        altered = {"reason": "uske/report-altered"}
        self.adapter.apply(
            [
                event("sha256:h", "2026-12-19T10:00:00Z", "inconclusive",
                      source="sha256:a", **altered),
                event("sha256:a", "2026-12-19T10:00:00Z", "inconclusive",
                      rebuilt="sha256:h", **altered),
            ]
        )  # fmt: skip
        issue = self.gh.only("acme/policies")
        self.assertIn("### Find who altered a kept report", issue["body"])
        self.adapter.apply(
            [event("sha256:a", "2026-12-20T10:00:00Z", "direct-placement")]
        )
        self.assertEqual(issue["state"], "closed")

    def test_a_placed_image_gone_from_the_registry_leaves_the_issue(self):
        first = event("sha256:a", "2026-12-19T10:00:00Z", standing=True)
        gone = {"removed": "sha256:p"}
        self.adapter.apply([first])
        issue = self.gh.only("acme/team-a")
        # still placed elsewhere: stays
        self.adapter.apply(
            [event("sha256:a", "2026-12-19T10:00:01Z", standing=True, **gone)]
        )
        self.assertEqual(issue["state"], "open")
        self.adapter.apply([event("sha256:a", "2026-12-19T10:00:02Z", **gone)])
        self.assertEqual(issue["state"], "closed")

    def test_a_placed_image_analyzed_again_answers_for_its_source(self):
        """Its line is on its own digest; the entry, written by a replay, on its source's."""
        at = "2026-12-19T10:00:0{}Z".format
        renewed = {"standing": True, "source": "sha256:a"}
        for state, left in (("direct-placement", []), ("rejected", ["sha256:p"])):
            with self.subTest(state):
                self.setUp()
                self.adapter.apply([event("sha256:a", at(0), standing=True)])
                issue = self.gh.only("acme/team-a")
                self.adapter.apply([event("sha256:p", at(1), state, **renewed)])
                self.assertEqual(issue["state"], "open" if left else "closed")
                listed = [
                    d for d in ("sha256:a", "sha256:p") if f"`{d}`" in issue["body"]
                ]
                self.assertEqual(listed, left)

    def test_an_unfinished_analysis_leaves_the_image_to_replace(self):
        self.adapter.apply([event("sha256:a", "2026-12-19T10:00:00Z", standing=True)])
        self.adapter.apply(
            [
                event(
                    "sha256:p", "2026-12-19T10:00:01Z", "inconclusive",
                    standing=True, source="sha256:a",
                )
            ]
        )  # fmt: skip
        issue = self.gh.only("acme/team-a")
        self.assertEqual(issue["state"], "open")
        self.assertIn("sha256:a", issue["body"])

    def test_a_resent_or_older_event_changes_nothing(self):
        first = event("sha256:a", "2026-12-19T10:00:00Z")
        later = event("sha256:a", "2026-12-19T11:00:00Z", "placed-by-exception")
        self.adapter.apply([first, later, event("sha256:b", "2026-12-19T10:00:00Z")])
        self.gh.calls.clear()
        self.assertEqual(self.adapter.apply([first, later]), [])
        self.assertEqual(
            [m for m, _ in self.gh.calls], ["GET", "GET"]
        )  # owners, operators
        self.assertIn("1 image blocked", self.gh.only("acme/team-a")["title"])

    def test_of_two_issues_on_one_key_the_open_one_is_kept(self):
        self.adapter.apply([event("sha256:a", "2026-12-19T10:00:00Z")])
        [first] = self.gh.issues["acme/team-a"]
        self.gh.issues["acme/team-a"].append({**first, "number": 2, "state": "closed"})
        adapter = GitHubIssues(CONFIG, self.gh)
        changes = adapter.apply(
            [event("sha256:a", "2026-12-19T11:00:00Z", "abandoned")]
        )
        self.assertEqual(
            changes, [{"repository": "acme/team-a", "issue": 1, "action": "closed"}]
        )

    def test_a_lagging_list_never_opens_a_second_issue(self):
        self.gh.lag = True
        self.adapter.apply([event("sha256:a", "2026-12-19T10:00:00Z")])
        changes = self.adapter.apply([event("sha256:b", "2026-12-19T10:01:00Z")])
        self.assertEqual(changes[0]["action"], "updated")
        self.assertIn("2 images", self.gh.only("acme/team-a")["title"])

    def test_no_issue_for_images_never_rejected(self):
        self.assertEqual(
            self.adapter.apply(
                [event("sha256:a", "2026-12-19T10:00:00Z", "direct-placement")]
            ),
            [],
        )
        self.assertNotIn("POST", [m for m, _ in self.gh.calls])

    def test_unowned_lines_go_to_the_default_repository(self):
        self.adapter.apply([event("sha256:a", "2026-12-19T10:00:00Z", owners=())])
        self.assertIn(github_issues.UNOWNED, self.gh.only("acme/policies")["title"])

    def test_issues_of_others_and_pull_requests_are_left_alone(self):
        self.gh.issues["acme/team-a"] = [
            {
                "number": 1,
                "state": "open",
                "labels": ["uske"],
                "body": "written by a person",
            },
            {
                "number": 2,
                "state": "open",
                "labels": ["uske"],
                "body": None,
                "pull_request": {},
            },
        ]
        self.adapter.apply([event("sha256:a", "2026-12-19T10:00:00Z")])
        self.assertEqual(
            self.gh.issues["acme/team-a"][0]["body"], "written by a person"
        )
        self.assertEqual(len(self.gh.issues["acme/team-a"]), 3)

    def test_reads_every_page(self):
        self.gh.issues["acme/team-a"] = [
            {"number": n, "state": "closed", "labels": ["uske"], "body": ""}
            for n in range(1, 151)
        ]
        self.adapter.apply([event("sha256:a", "2026-12-19T10:00:00Z")])
        team_a = [p for m, p in self.gh.calls if m == "GET" and "/team-a/" in p]
        self.assertEqual(len(team_a), 2)

    def test_rows_are_capped(self):
        adapter = GitHubIssues(CONFIG.model_copy(update={"reports_url": None}), self.gh)
        many = [
            event(f"sha256:{n:04d}", f"2026-12-19T10:{n // 60:02d}:{n % 60:02d}Z")
            for n in range(github_issues.ROWS + 3)
        ]
        adapter.apply(many)
        body = self.gh.only("acme/team-a")["body"]
        self.assertIn("And 3 more", body)
        self.assertIn("`reports/redis-7/", body)
        self.assertEqual(len(Tracked.parse(body).images), github_issues.ROWS + 3)

    def test_sections_by_action(self):
        self.adapter.apply(
            [
                event("sha256:a", "2026-12-19T10:00:00Z"),
                event(
                    "sha256:b",
                    "2026-12-19T10:00:00Z",
                    reason="uske/remediation-undeclared",
                ),
                event(
                    "sha256:c",
                    "2026-12-19T10:00:00Z",
                    "inconclusive",
                    reason="uske/unknown-track",
                ),
                event("sha256:d", "2026-12-19T10:00:00Z", "remediation-required"),
                event(
                    "sha256:e",
                    "2026-12-19T10:00:00Z",
                    "inconclusive",
                    reason="uske/reopened",
                ),
            ]
        )
        issue = self.gh.only("acme/team-a")
        self.assertIn("3 images blocked", issue["title"])
        body = issue["body"]
        policy, upstream = (
            body.index("### Fix the policy"),
            body.index("### Wait for a fixed"),
        )
        self.assertLess(policy, upstream)
        self.assertLess(policy, body.index("`sha256:b`"), upstream)
        self.assertLess(body.index("`sha256:c`"), upstream)
        self.assertGreater(body.index("`sha256:a`"), upstream)
        for absent in ("sha256:d", "sha256:e"):
            self.assertNotIn(f"`{absent}`", body)
        self.assertFalse(
            self.gh.issues.get("acme/policies")
        )  # nothing for the operators

    def test_the_operators_hear_of_what_stays_inconclusive(self):
        config = CONFIG.model_copy(update={"operators_repository": "acme/ops"})
        adapter = GitHubIssues(config, self.gh)
        failed = {"reason": "regis/exit-1"}
        adapter.apply(
            [event("sha256:a", "2026-12-19T10:00:00Z", "inconclusive", **failed)]
        )
        self.assertFalse(self.gh.issues.get("acme/ops"))  # once may be a hiccup
        changes = adapter.apply(
            [event("sha256:a", "2026-12-19T11:00:00Z", "inconclusive", **failed)]
        )
        self.assertEqual(
            changes, [{"repository": "acme/ops", "issue": 1, "action": "opened"}]
        )
        issue = self.gh.only("acme/ops")
        self.assertEqual(issue["title"], "uske: 1 image not judged, policy redis-7")
        self.assertIn("### Fix the screening", issue["body"])
        self.assertNotIn(
            "uske/reopened", issue["body"]
        )  # no lines to merge for operators
        self.assertFalse(self.gh.issues.get("acme/team-a"))  # never the owners'
        adapter.apply([event("sha256:a", "2026-12-19T12:00:00Z", "direct-placement")])
        self.assertEqual(issue["state"], "closed")

    def test_a_replay_counts_the_streak_from_the_journal(self):
        lines = [
            event(
                "sha256:a",
                f"2026-12-19T1{n}:00:00Z",
                "inconclusive",
                reason="uske/no-transit",
            )
            for n in range(2)
        ]
        GitHubIssues(CONFIG, self.gh).apply(lines)
        self.assertIn("not judged", self.gh.only("acme/policies")["title"])
        self.gh.calls.clear()
        self.assertEqual(GitHubIssues(CONFIG, self.gh).apply(lines), [])

    def test_a_streak_is_broken_by_a_verdict(self):
        failed = {"reason": "regis/exit-1"}
        self.adapter.apply(
            [event("sha256:a", "2026-12-19T10:00:00Z", "inconclusive", **failed)]
        )
        self.adapter.apply(
            [event("sha256:a", "2026-12-19T11:00:00Z", "direct-placement")]
        )
        self.adapter.apply(
            [event("sha256:a", "2026-12-19T12:00:00Z", "inconclusive", **failed)]
        )
        self.assertFalse(self.gh.issues.get("acme/policies"))


class ConfigTest(unittest.TestCase):
    def write(self, text):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "adapter.yaml"
        path.write_text(text)
        return str(path)

    def test_reads_a_file(self):
        config = github_issues.load_config(
            self.write(
                f"default_repository: acme/policies\nrepositories:\n  {TEAM_A}: acme/team-a\n"
            )
        )
        self.assertEqual(config.repository(TEAM_A), "acme/team-a")
        self.assertEqual(config.repository(TEAM_B), "acme/policies")
        self.assertEqual(config.repository(github_issues.OPERATORS), "acme/policies")
        self.assertEqual(config.inconclusive_after, 2)

    def test_refusals(self):
        for text, said in (
            ("default_repository: nope\n", "owner/name"),
            (
                "default_repository: a/b\nrepositories: {x: 'not a repo'}\n",
                "x: expected",
            ),
            ("default_repository: a/b\ntoken: s\n", "token"),
            ("[", "while parsing"),
        ):
            with self.subTest(text=text), self.assertRaisesRegex(AdapterError, said):
                github_issues.load_config(self.write(text))
        with self.assertRaises(AdapterError):
            github_issues.load_config("/nonexistent.yaml")

    def test_check_refuses_what_uske_does_not_write(self):
        with self.assertRaisesRegex(AdapterError, "not a uske journal event"):
            github_issues.check({"specversion": "1.0"})
        ok = event("sha256:a", "2026-12-19T10:00:00Z")
        self.assertIs(github_issues.check(ok), ok)


class HttpTest(unittest.TestCase):
    def test_http_request_speaks_to_the_api(self):
        seen = {}

        class Response(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def urlopen(req, timeout):
            seen.update(
                url=req.full_url, auth=req.get_header("Authorization"), data=req.data
            )
            return Response(b'{"number": 7}')

        with mock.patch.object(urllib.request, "urlopen", urlopen):
            got = github_issues.http_request("tok", "https://ghe.test/api/v3/")(
                "POST", "/repos/a/b/issues", {"t": 1}
            )
        self.assertEqual(got, {"number": 7})
        self.assertEqual(seen["url"], "https://ghe.test/api/v3/repos/a/b/issues")
        self.assertEqual(seen["auth"], "Bearer tok")

    def test_http_errors_are_adapter_errors(self):
        import urllib.error

        def refused(req, timeout):
            raise urllib.error.HTTPError(req.full_url, 403, "no", {}, None)

        def down(req, timeout):
            raise urllib.error.URLError("unreachable")

        for fake, said in ((refused, "HTTP 403"), (down, "unreachable")):
            with (
                mock.patch.object(urllib.request, "urlopen", fake),
                self.assertRaisesRegex(AdapterError, said),
            ):
                github_issues.http_request("t")("GET", "/x")


class CommandTest(unittest.TestCase):
    def setUp(self):
        self.gh = FakeGitHub()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.config = self.tmp / "adapter.yaml"
        self.config.write_text("default_repository: acme/policies\n")
        patch = mock.patch.object(
            github_issues, "http_request", lambda token, api: self.gh
        )
        patch.start()
        self.addCleanup(patch.stop)

    def run_cli(self, *argv, env=None):
        out, err = io.StringIO(), io.StringIO()
        env = {"GITHUB_TOKEN": "t", **(env or {})}
        with (
            mock.patch.dict("os.environ", env),
            contextlib.redirect_stdout(out),
            contextlib.redirect_stderr(err),
        ):
            code = cli.main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def test_replays_a_journal_and_again_changes_nothing(self):
        results = self.tmp / "results"
        line = {
            "ts": "2026-12-19T10:00:00Z",
            "ref": "r",
            "digest": "sha256:a",
            "state": "rejected",
            "ruleset": "x",
        }
        DirStore(results).append(
            "p", [line], envelope=events.Envelope(INSTANCE, "p", (TEAM_A,))
        )
        code, out, _ = self.run_cli(
            "adapt", "github", "--config", str(self.config), "--results", str(results)
        )
        self.assertEqual(code, 0)
        self.assertEqual(
            json.loads(out),
            [{"repository": "acme/policies", "issue": 1, "action": "opened"}],
        )
        code, out, _ = self.run_cli(
            "adapt",
            "github",
            "--config",
            str(self.config),
            "--results",
            str(results),
            "--policy-name",
            "p",
        )
        self.assertEqual(json.loads(out), [])
        self.gh.fail = True
        self.gh.issues.clear()
        code, _, err = self.run_cli(
            "adapt", "github", "--config", str(self.config), "--results", str(results)
        )
        self.assertEqual(code, 1)
        self.assertIn("p: GitHub: HTTP 502", err)

    def test_refuses_without_a_token_or_a_good_config(self):
        code, _, err = self.run_cli(
            "adapt",
            "github",
            "--config",
            str(self.config),
            "--results",
            ".",
            env={"GITHUB_TOKEN": ""},
        )
        self.assertEqual(code, 1)
        self.assertIn("issues: write", err)
        code, _, err = self.run_cli(
            "adapt", "github", "--config", str(self.tmp / "none"), "--results", "."
        )
        self.assertEqual(code, 1)

    def test_listen_address(self):
        self.assertEqual(cli._address(":8080"), ("0.0.0.0", 8080))
        self.assertEqual(cli._address("127.0.0.1:9"), ("127.0.0.1", 9))
        with self.assertRaises(cli.argparse.ArgumentTypeError):
            cli._address("nope")


class ReceiverTest(unittest.TestCase):
    """notify -> receiver -> adapter, over a real socket."""

    def setUp(self):
        self.gh = FakeGitHub()
        adapter = GitHubIssues(CONFIG, self.gh)

        def handle(received):
            try:
                return adapter.apply([github_issues.check(e) for e in received])
            except AdapterError as exc:
                if "not a uske" in str(exc):
                    raise receive.Rejected(str(exc)) from exc
                raise

        self.httpd = receive.server(("127.0.0.1", 0), handle, "secret", AdapterError)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}/"
        self.addCleanup(self.httpd.server_close)
        self.addCleanup(self.httpd.shutdown)

    def post(self, body: bytes, content_type=receive.STRUCTURED, token="secret"):
        headers = {"Content-Type": content_type}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        req = urllib.request.Request(
            self.url, data=body, headers=headers, method="POST"
        )
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read())

    def test_notify_reaches_github_through_the_receiver(self):
        from uske import notify

        with tempfile.TemporaryDirectory() as tmp:
            store = DirStore(tmp)
            line = {
                "ts": "2026-12-19T10:00:00Z",
                "ref": "r",
                "digest": "sha256:a",
                "state": "rejected",
                "ruleset": "x",
            }
            store.append(
                "redis-7",
                [line],
                envelope=events.Envelope(INSTANCE, "redis-7", (TEAM_A,)),
            )
            [d] = notify.deliver(
                store, "redis-7", [self.url], notify.http_post("secret")
            )
            self.assertEqual(d.as_dict(), {"sink": self.url, "sent": 1})
        self.assertIn("1 image", self.gh.only("acme/team-a")["title"])

    def test_batch_mode_and_refusals(self):
        import urllib.error

        one = event("sha256:a", "2026-12-19T10:00:00Z")
        code, got = self.post(
            json.dumps([one]).encode(), receive.BATCH + "; charset=UTF-8"
        )
        self.assertEqual((code, got["applied"]), (200, 1))
        self.assertEqual(self.post(b"{}", token="wrong")[0], 401)
        self.assertEqual(self.post(b"{}", token=None)[0], 401)
        self.assertEqual(self.post(b"{}", "application/json")[0], 415)
        self.assertEqual(self.post(b"{", receive.STRUCTURED)[0], 400)
        self.assertEqual(self.post(b"[1]", receive.BATCH)[0], 400)
        self.assertEqual(self.post(b'{"specversion": "1.0"}')[0], 400)
        self.gh.fail = True
        self.assertEqual(self.post(json.dumps(one).encode())[0], 502)
        with urllib.request.urlopen(self.url, timeout=5) as r:
            self.assertEqual(r.status, 200)

    def test_a_body_too_large_is_refused(self):
        req = urllib.request.Request(
            self.url,
            data=b"x",
            method="POST",
            headers={
                "Authorization": "Bearer secret",
                "Content-Type": receive.STRUCTURED,
                "Content-Length": str(receive.MAX_BODY + 1),
            },
        )
        try:
            urllib.request.urlopen(req, timeout=5)
        except urllib.error.HTTPError as exc:
            self.assertEqual(exc.code, 413)


class WorkflowTest(unittest.TestCase):
    """extra-notify.yml: opt-in, and the only uske workflow that asks for issues: write."""

    WORKFLOWS = Path(__file__).parent.parent / ".github" / "workflows"

    def load(self, name):
        import yaml

        return yaml.safe_load((self.WORKFLOWS / name).read_text())

    def test_the_notify_job_holds_issues_write_and_nothing_more(self):
        flow = self.load("extra-notify.yml")
        self.assertEqual(flow["permissions"], {})
        [job] = flow["jobs"].values()
        self.assertEqual(job["permissions"], {"contents": "read", "issues": "write"})
        self.assertLessEqual(job["timeout-minutes"], 30)
        self.assertNotIn(
            "issues",
            json.dumps(self.load("extra-screen.yml")["jobs"]["screen"]["permissions"]),
        )

    def test_the_bench_opens_issues_on_a_manual_run_only(self):
        job = self.load("extra-screen-example.yml")["jobs"]["notify"]
        self.assertEqual(job["if"], "github.event_name == 'workflow_dispatch'")
        self.assertEqual(job["uses"], "$/.github/workflows/extra-notify.yml")

    def test_release_please_bumps_its_version(self):
        config = json.loads(
            (self.WORKFLOWS.parent.parent / "release-please-config.json").read_text()
        )
        paths = [f["path"] for f in config["packages"]["."]["extra-files"]]
        self.assertIn(".github/workflows/extra-notify.yml", paths)
