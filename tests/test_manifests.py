"""The manifests as kustomize renders them: who mounts the journal, and the two ceilings.

Each test names the scenario of `specs/screening-fan-out/spec.md` (change
`screen-and-policy-fan-out`) it makes true. Skipped where kubectl is missing; `mise run lint` runs
it after `argo lint`.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import tomllib
import unittest
from pathlib import Path

import yaml

from uske import telemetry

ROOT = Path(__file__).resolve().parent.parent
JOURNAL = "uske-results"


def render_all(overlay: str) -> list[dict]:
    out = subprocess.run(
        ["kubectl", "kustomize", str(ROOT / "deploy" / overlay)],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    return [doc for doc in yaml.safe_load_all(out) if doc]


def render(overlay: str, kind: str = "WorkflowTemplate") -> dict[str, dict]:
    """The overlay's objects of `kind`, by name."""
    return {
        doc["metadata"]["name"]: doc
        for doc in render_all(overlay)
        if doc.get("kind") == kind
    }


def shell(template: dict) -> str:
    """What a template runs: its command, args and script source, as one text."""
    pod = template.get("container") or template.get("script") or {}
    parts = pod.get("command", []) + pod.get("args", []) + [pod.get("source", "")]
    return "\n".join(str(part) for part in parts)


def keys(node: object) -> list[str]:
    """Every `s3.key` under `node`."""
    if isinstance(node, dict):
        found = [node["s3"]["key"]] if isinstance(node.get("s3"), dict) else []
        return found + [k for value in node.values() for k in keys(value)]
    if isinstance(node, list):
        return [k for value in node for k in keys(value)]
    return []


# a token in a URL: git writes the remote URL to .git/config, a disk Argo may upload
TOKEN_IN_URL = re.compile(r"://[^\s\"']*\$\{?TOKEN\b")


def mounts(spec: dict, claim: str) -> dict[str, list[dict]]:
    """template name -> its mounts of the volume backed by `claim`."""
    found: dict[str, list[dict]] = {}
    for template in spec["templates"]:
        volumes = spec.get("volumes", []) + template.get("volumes", [])
        names = {
            v["name"]
            for v in volumes
            if v.get("persistentVolumeClaim", {}).get("claimName") == claim
        }
        pod = template.get("container") or template.get("script") or {}
        hits = [m for m in pod.get("volumeMounts", []) if m["name"] in names]
        if hits:
            found[template["name"]] = hits
    return found


@unittest.skipUnless(shutil.which("kubectl"), "kubectl renders the manifests")
class Manifests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.base = render("base")
        cls.kind = render("kind")

    def test_no_template_mounts_the_journal(self) -> None:
        """*Le rendu des manifestes*: the journal lives under the S3 prefix, on no volume."""
        for overlay in (self.base, self.kind):
            for name in ("uske-screening", "uske-policy"):
                with self.subTest(template=name):
                    self.assertEqual(mounts(overlay[name]["spec"], JOURNAL), {})
        child = self.base["uske-policy"]["spec"]
        self.assertNotIn("volumeClaimTemplates", child)
        claims = [
            (template["name"], volume["name"])
            for template in [{"name": "<workflow>", **child}] + child["templates"]
            for volume in template.get("volumes", [])
            if "persistentVolumeClaim" in volume
        ]
        self.assertEqual(claims, [])
        parent = self.base["uske-screening"]["spec"]
        self.assertEqual(
            [c["metadata"]["name"] for c in parent["volumeClaimTemplates"]], ["work"]
        )
        self.assertEqual(
            [
                v["name"]
                for t in [parent] + parent["templates"]
                for v in t.get("volumes", [])
                if "persistentVolumeClaim" in v
            ],
            [],
        )

    def test_the_journal_is_imported_then_written_by_each_child(self) -> None:
        """*A failed import*, *The storage refuses the write*: no snapshot, no merge."""
        parent = {
            t["name"]: t for t in self.base["uske-screening"]["spec"]["templates"]
        }
        steps = [
            step["name"] for group in parent["screening"]["steps"] for step in group
        ]
        self.assertLess(steps.index("import"), steps.index("policy"))
        (imported,) = [
            step
            for group in parent["screening"]["steps"]
            for step in group
            if step["name"] == "import"
        ]
        self.assertIn(
            "import --policies /work/repo/{{workflow.parameters.policies}} "
            "--results {{workflow.parameters.results}} --run {{workflow.name}}",
            shell(parent[imported["template"]]),
        )
        child = self.base["uske-policy"]["spec"]["templates"]
        args = [
            str(param.get("value", ""))
            for t in child
            for group in t.get("steps", [])
            for step in group
            for param in step.get("arguments", {}).get("parameters", [])
            if param["name"] == "args"
        ]
        records = [a for a in args if a.startswith("record ")]
        self.assertEqual(len(records), 7)
        replays = [a for a in args if a.startswith("replay-record ")]
        self.assertEqual(len(replays), 1)
        for arg in records + replays:
            with self.subTest(args=arg):
                self.assertIn("--since {{workflow.parameters.epoch}}", arg)
                self.assertIn('--run "{{workflow.parameters.run}}"', arg)
                self.assertIn("--results {{workflow.parameters.results}}", arg)
        for arg in args:
            self.assertNotIn("/work/results", arg)
        for wt in self.base.values():
            for template in wt["spec"]["templates"]:
                text = yaml.safe_dump(template)
                with self.subTest(
                    template=f"{wt['metadata']['name']}/{template['name']}"
                ):
                    for word in ("snapshot", "merge", "uske export"):
                        self.assertNotIn(word, text)

    def test_a_renewal_writes_under_the_lock_of_the_policy(self) -> None:
        """It analyzes without the lock a screening's child holds, and writes with it."""
        child = {
            t["name"]: t for t in self.base["uske-renewal-policy"]["spec"]["templates"]
        }
        self.assertEqual(
            child["write"]["synchronization"],
            self.base["uske-policy"]["spec"]["synchronization"],
        )
        self.assertNotIn("synchronization", self.base["uske-renewal-policy"]["spec"])
        unlocked = {
            str(param.get("value")).split()[0]
            for name in ("main", "renew")
            for group in child[name]["steps"]
            for step in group
            for param in step.get("arguments", {}).get("parameters", [])
            if param["name"] == "args"
        }
        self.assertEqual(unlocked, {"renew-pending", "resolve"})

    def test_a_failed_policy_fails_the_renewal_pass(self) -> None:
        """Argo reads a `withParam` group under `continueOn` as Succeeded, whatever its items did:
        the failed child must fail the group itself."""
        templates = self.base["uske-renewal"]["spec"]["templates"]
        main = next(t for t in templates if t["name"] == "renewal")
        group = next(g for g in main["steps"] if g[0]["name"] == "policy")
        self.assertNotIn("continueOn", group[0])
        self.assertIs(main["failFast"], False)  # the other policies go on
        # beside the policies: a step after a failed group never runs
        self.assertIn("unreadable", [step["name"] for step in group])

    def test_the_renewal_has_what_the_templates_it_references_read(self) -> None:
        """A referenced template finds its parameters in the Workflow that runs it."""
        for caller in ("uske-renewal", "uske-renewal-policy"):
            spec = self.base[caller]["spec"]
            known = {p["name"] for p in spec["arguments"]["parameters"]}
            refs = {
                (step["templateRef"]["name"], step["templateRef"]["template"])
                for t in spec["templates"]
                for group in t.get("steps", [])
                for step in group
                if "templateRef" in step
            }
            while refs:
                owner, name = refs.pop()
                (found,) = [
                    t
                    for t in self.base[owner]["spec"]["templates"]
                    if t["name"] == name
                ]
                refs |= {
                    (owner, step["template"])
                    for group in found.get("steps", [])
                    for step in group
                }
                read = set(
                    re.findall(r"workflow\.parameters\.([\w-]+)", json.dumps(found))
                )
                with self.subTest(caller=caller, template=name):
                    self.assertLessEqual(read, known)

    def test_every_journal_reader_has_its_credentials(self) -> None:
        """review finding 2: keys from the Secret, the address from the ConfigMap."""
        for wt in self.base.values():
            templates = {t["name"]: t for t in wt["spec"]["templates"]}
            readers = {n for n, t in templates.items() if "--results" in shell(t)}
            readers |= {
                step["template"]
                for t in templates.values()
                for group in t.get("steps", [])
                for step in group
                if "template" in step
                for param in step.get("arguments", {}).get("parameters", [])
                if param["name"] == "args" and "--results" in str(param.get("value"))
            }
            for name in readers:
                with self.subTest(template=f"{wt['metadata']['name']}/{name}"):
                    env = {
                        e["name"]: e.get("valueFrom", {})
                        for e in templates[name]["container"].get("env", [])
                    }
                    self.assertEqual(
                        env["AWS_ACCESS_KEY_ID"]["secretKeyRef"]["name"], "uske-journal"
                    )
                    self.assertEqual(
                        env["AWS_ENDPOINT_URL"]["configMapKeyRef"]["name"],
                        "uske-journal",
                    )
        parent = {
            t["name"]: t for t in self.base["uske-screening"]["spec"]["templates"]
        }
        self.assertIn("--results", shell(parent["import"]))
        child = {t["name"]: t for t in self.base["uske-policy"]["spec"]["templates"]}
        # what classify keeps comes back under the directory record reads (reports.py)
        self.assertIn("--reports /tmp/judged", shell(child["record-judged"]))
        (kept,) = [
            a
            for a in child["classify"]["outputs"]["artifacts"]
            if a["name"] == "report"
        ]
        (read,) = [
            a
            for a in child["record-judged"]["inputs"]["artifacts"]
            if a["name"] == "reports"
        ]
        inner = kept["path"].removeprefix("/work/kept/reports/")
        self.assertEqual(read["path"], "/tmp/judged/reports")
        # the trailing "/" is what makes Argo's GC delete a directory
        self.assertEqual(kept["s3"]["key"], f"{read['s3']['key']}{inner}/")
        self.assertTrue(
            {"uske", "uske-read", "record", "record-judged"}
            <= {
                n
                for n, t in child.items()
                if "AWS_ACCESS_KEY_ID"
                in {e["name"] for e in t.get("container", {}).get("env", [])}
            }
        )

    def test_no_token_on_disk(self) -> None:
        """review C1: no remote URL carries the token; the child's .git always goes."""
        for overlay in (self.base, self.kind):
            for wt in overlay.values():
                for template in wt["spec"]["templates"]:
                    with self.subTest(
                        template=f"{wt['metadata']['name']}/{template['name']}"
                    ):
                        self.assertIsNone(TOKEN_IN_URL.search(shell(template)))
        templates = {
            t["name"]: t for t in self.base["uske-policy"]["spec"]["templates"]
        }
        checkout = shell(templates["checkout"])
        self.assertLess(
            checkout.index("trap 'rm -rf /work/repo/.git' EXIT"), checkout.index("git ")
        )
        self.assertIn("http.extraHeader", checkout)
        analyze = templates["regis-analyze"]
        mounts = {
            m["name"]: m["mountPath"] for m in analyze["container"]["volumeMounts"]
        }
        self.assertEqual(mounts["grype"], "/grype")
        (db,) = [a for a in analyze["inputs"]["artifacts"] if a["name"] == "grype-db"]
        self.assertTrue(db["path"].startswith("/grype/"))
        parent = {
            t["name"]: t for t in self.base["uske-screening"]["spec"]["templates"]
        }
        self.assertIn("http.extraHeader", shell(parent["checkout"]))

    def test_a_policy_name_always_follows_a_fixed_directory(self) -> None:
        """review I3, M5: no policy named `done` or `policies` meets another key."""
        name = "{{workflow.parameters.name}}"
        found = keys(self.base["uske-policy"]) + keys(self.base["uske-screening"])
        # the one key outside `runs/`: the database the refresh distributes, read by regis-analyze
        (refresh,) = [
            d
            for d in yaml.safe_load_all(
                (ROOT / "deploy" / "base" / "grype-db.yaml").read_text()
            )
            if d and d["kind"] == "WorkflowTemplate"
        ]
        (shared,) = [k for k in keys(refresh) if k.endswith(".tar.zst")]
        readers = [
            t["name"]
            for doc in ("uske-policy", "uske-screening")
            for t in self.base[doc]["spec"]["templates"]
            if shared in keys(t.get("inputs"))
        ]
        self.assertEqual(readers, ["regis-analyze"])
        for doc in ("uske-policy", "uske-screening"):
            for t in self.base[doc]["spec"]["templates"]:
                self.assertNotIn(shared, keys(t.get("outputs")))
        for key in (k for k in found if k != shared):
            with self.subTest(key=key):
                self.assertTrue(key.startswith("runs/{{workflow."), key)
                if name in key:
                    before = key.split(name)[0].rstrip("/").rsplit("/", 1)[-1]
                    self.assertIn(before, {"done", "policies"})

    def test_artifact_gc(self) -> None:
        """review I6: a child's work goes with it, what the parent reads is kept."""
        for name in ("uske-policy", "uske-screening"):
            gc = self.base[name]["spec"]["artifactGC"]
            self.assertEqual(gc["strategy"], "OnWorkflowDeletion")
        kept = {}
        for template in self.base["uske-policy"]["spec"]["templates"]:
            for artifact in template.get("outputs", {}).get("artifacts", []):
                if artifact.get("artifactGC"):
                    kept[artifact["name"]] = artifact["artifactGC"]["strategy"]
        self.assertEqual(kept, {"done": "Never"})
        templates = {
            t["name"]: t for t in self.base["uske-policy"]["spec"]["templates"]
        }
        self.assertNotIn("outputs", templates["uske-read"])
        steps = {
            step["name"]: step
            for group in templates["policy"]["steps"] + templates["staged"]["steps"]
            for step in group
        }
        self.assertEqual(steps["pending"]["template"], "uske-read")
        for gate in ("policy", "staged"):  # both gates compare the track's playbook
            [pending] = [
                step
                for group in templates[gate]["steps"]
                for step in group
                if step["name"] == "pending"
            ]
            [args] = [
                p["value"]
                for p in pending["arguments"]["parameters"]
                if p["name"] == "args"
            ]
            self.assertIn(
                "--playbooks /work/repo/{{workflow.parameters.playbooks}}", args
            )
        self.assertEqual(steps["resolve"]["template"], "uske-read")
        for template in self.base["uske-policy"]["spec"]["templates"]:
            for group in template.get("steps", []):
                for step in group:
                    for art in step.get("arguments", {}).get("artifacts", []):
                        self.assertNotIn("steps.pending.", art.get("from", ""))
                        self.assertNotIn("steps.resolve.", art.get("from", ""))

    def test_no_list_is_passed_as_a_parameter(self) -> None:
        """review I5: an environment string stops at 128 KiB, ~1,300 policies."""
        aggregate = re.compile(r"\{\{steps\.[^.}]+\.outputs\.(result|parameters)\}\}")
        for wt in self.base.values():
            for template in wt["spec"]["templates"]:
                for group in template.get("steps", []):
                    for step in group:
                        for param in step.get("arguments", {}).get("parameters", []):
                            with self.subTest(step=step["name"], param=param["name"]):
                                self.assertIsNone(
                                    aggregate.search(str(param.get("value", "")))
                                )
                pod = template.get("container") or template.get("script") or {}
                for env in pod.get("env", []):
                    self.assertNotIn("POLICIES", env["name"])

    def test_the_children_role(self) -> None:
        """review I4: blockOwnerDeletion needs the owner's finalizers."""
        rules = render("base", "Role")["uske-children"]["rules"]
        self.assertIn(
            {
                "apiGroups": ["argoproj.io"],
                "resources": ["workflows/finalizers"],
                "verbs": ["update"],
            },
            rules,
        )

    def test_a_replay_costs_one_pod_when_nothing_is_owed(self) -> None:
        """Every step after `replay-plan` has a condition, and no replay analyzes an image."""
        templates = {
            t["name"]: t for t in self.base["uske-policy"]["spec"]["templates"]
        }
        steps = [s for group in templates["policy"]["steps"] for s in group]
        names = [s["name"] for s in steps]
        start = names.index("replay-plan")
        self.assertGreater(start, names.index("second-gate"))
        self.assertNotIn("when", steps[start])
        for step in steps[start + 1 :]:
            with self.subTest(step=step["name"]):
                self.assertIn("when", step)
        self.assertIn("regis evaluate", shell(templates["regis-evaluate"]))
        self.assertNotIn("regis analyze", shell(templates["regis-evaluate"]))

    def test_re_judgments_are_never_signed_with_the_admission_key(self) -> None:
        """*No key for the re-judgments*: without a complete Secret of its own, the step signs
        nothing and names what to create."""
        templates = {
            t["name"]: t for t in self.base["uske-policy"]["spec"]["templates"]
        }
        container = templates["knock-sign"]["container"]
        for variable in container["env"]:
            source = variable["valueFrom"]["secretKeyRef"]
            self.assertEqual(
                (source["name"], source["optional"]), ("uske-verdict-signer", True)
            )
        script = container["args"][0].replace("{{workflow.parameters.name}}", "p")
        script = script.replace("/work/verdicts", "verdicts")
        admission = '{"key": "/keys/admission/cosign.pub"}'
        for own, signs in (
            ({}, False),
            ({"VERDICT_SIGNER": "key", "VERDICT_ADMISSION_SIGNER": admission}, False),
            ({"VERDICT_SIGNER": "key", "VERDICT_KEY_REF": "/k"}, False),
            (
                {"VERDICT_SIGNER": "key", "VERDICT_KEY_REF": "/k",
                 "VERDICT_ADMISSION_SIGNER": admission},
                True,
            ),
            ({"VERDICT_SIGNER": "keyless", "VERDICT_ADMISSION_SIGNER": admission}, True),
        ):  # fmt: skip
            with self.subTest(own=own), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                (root / "verdicts").mkdir()
                knock = root / "knock"
                knock.write_text('#!/bin/sh\necho "{}" > p.signed.json\nexit 2\n')
                knock.chmod(0o755)
                done = subprocess.run(
                    ["sh", "-c", script],
                    cwd=root,
                    env={"PATH": f"{root}:{os.environ['PATH']}", **own},
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(done.returncode == 0, signs, done.stderr)
                self.assertEqual((root / "verdicts" / "p.signed.json").exists(), signs)
                if not signs:
                    self.assertIn("uske-verdict-signer", done.stderr)

    def test_both_ceilings_are_one(self) -> None:
        """*La base et le banc*: policies at a time and judgements at a time, both 1."""
        for overlay in (self.base, self.kind):
            for name in ("uske-screening", "uske-policy"):
                with self.subTest(template=name):
                    self.assertEqual(overlay[name]["spec"]["parallelism"], 1)

    def test_the_bench_patches_hit_the_templates_they_name(self) -> None:
        """deploy/kind patches by index: a moved template must fail here, not on the bench."""
        templates = {
            t["name"]: t for t in self.kind["uske-policy"]["spec"]["templates"]
        }
        for name, wanted in (
            ("regis-analyze", {"grype", "registry-ca"}),
            ("knock", {"registry-ca", "knock-key"}),
            ("knock-once", {"registry-ca", "knock-key"}),
            ("knock-sign", {"registry-ca", "admission-pub", "verdict-key"}),
            ("checkout", {"work", "repository"}),
        ):
            with self.subTest(template=name):
                found = {
                    m["name"] for m in templates[name]["container"]["volumeMounts"]
                }
                self.assertEqual(found, wanted)
        parent = {
            t["name"]: t for t in self.kind["uske-screening"]["spec"]["templates"]
        }
        found = {m["name"] for m in parent["checkout"]["container"]["volumeMounts"]}
        self.assertEqual(found, {"work", "repository"})

    def test_a_successful_pass_is_told_to_the_collector(self) -> None:
        """issue #201: by the step that runs only then, from variables nobody has to set."""
        for overlay in (self.base, self.kind):
            templates = {
                t["name"]: t for t in overlay["uske-policy"]["spec"]["templates"]
            }
            (step,) = [
                step
                for group in templates["main"]["steps"]
                for step in group
                if "uske screened" in shell(templates[step["template"]])
            ]
            self.assertEqual(step["when"], "{{steps.policy.status}} == Succeeded")
            pod = templates[step["template"]]["container"]
            env = {e["name"]: e.get("value") for e in pod["env"]}
            self.assertIn("USKE_INSTANCE", env)
            # read by Argo's executor too, whose default is gRPC
            self.assertEqual(env["OTEL_EXPORTER_OTLP_PROTOCOL"], telemetry.PROTOCOL)
            self.assertEqual(
                [next(iter(source.values())) for source in pod["envFrom"]],
                [{"name": "uske-telemetry", "optional": True}] * 2,
            )

    def test_promtool_reads_the_rules_as_the_prometheus_of_the_bench(self) -> None:
        (pod,) = [
            d["spec"]["template"]["spec"]["containers"][0]
            for d in render_all("kind")
            if d["kind"] == "Deployment" and d["metadata"]["name"] == "prometheus"
        ]
        tools = tomllib.loads((ROOT / "mise.toml").read_text())["tools"]
        version = tools["aqua:prometheus/prometheus"]
        self.assertIn(f":v{version}@", pod["image"])

    def test_the_bench_suspends_the_grype_db_refresh_and_fills_it_by_hand(self) -> None:
        crons = render("kind", "CronWorkflow")
        self.assertTrue(crons["grype-db"]["spec"]["suspend"])
        hand = yaml.safe_load((ROOT / "deploy" / "kind" / "grype-db.yaml").read_text())
        self.assertEqual(hand["kind"], "Workflow")
        self.assertEqual(hand["metadata"]["generateName"], "grype-db-")
        self.assertEqual(hand["spec"]["workflowTemplateRef"]["name"], "grype-db")
        self.assertIn("grype-db", self.kind)


if __name__ == "__main__":
    unittest.main()
