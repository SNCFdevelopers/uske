"""uske's models of knock's and regis's documents against copies of the schemas they publish.

uske reads part of each document (ADR-0005: a pydantic model at the boundary). The model is
uske's own, the schema the publisher's: this test checks that every field uske reads is one
the publisher writes, with a type it can hold, so that the two cannot drift unseen. The copies
live in tests/contracts/ and are refreshed by `mise run contracts`.
"""

import json
import unittest
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from uske import census, dtsync, gate, outcomes, playbooks, policies, standing

CONTRACTS = Path(__file__).parent / "contracts"
JSON_TYPES = {"string", "boolean", "array", "object", "integer", "number", "null"}


def load(path: Path) -> dict:
    return json.loads(path.read_text())


def resolve(node: dict, path: Path) -> tuple[dict, Path]:
    """Follow `$ref`s, local (`#/$defs/X`) or to a sibling file, and a nullable `anyOf`."""
    while True:
        if "$ref" in node:
            target, _, pointer = node["$ref"].partition("#")
            if target:
                path = (path.parent / target).resolve()
            node = load(path)
            for part in [p for p in pointer.split("/") if p]:
                node = node[part]
            continue
        options = [o for o in node.get("anyOf", []) if o.get("type") != "null"]
        if len(options) == 1 and "properties" not in node:
            node = options[0]
            continue
        return node, path


def types(node: dict, path: Path | None) -> set[str]:
    """The JSON types a schema node allows, null included; every type when it does not say.
    With `path` None, a `$ref` is uske's own nested model: an object."""
    if "anyOf" in node:
        return set().union(*(types(o, path) for o in node["anyOf"]))
    if "$ref" in node:
        if path is None:
            return {"object"}
        node, path = resolve(node, path)
        return types(node, path)
    if "const" in node:
        return {"string"} if isinstance(node["const"], str) else set(JSON_TYPES)
    kind = node.get("type")
    if kind is None:
        return set(JSON_TYPES)
    return {kind} if isinstance(kind, str) else set(kind)


def nested(model: type[BaseModel], name: str) -> list[type[BaseModel]]:
    """The models a field holds, alone, in a list or in a union; empty for a plain value."""
    found, todo = [], [model.model_fields[name].annotation]
    while todo:
        annotation: Any = todo.pop()
        if isinstance(annotation, type) and issubclass(annotation, BaseModel):
            found.append(annotation)
        else:
            todo.extend(getattr(annotation, "__args__", ()))
    return found


class Contract(unittest.TestCase):
    def assertReads(
        self, model: type[BaseModel], schema: Path, node: dict | None = None
    ):
        """Every field of `model` is a property of the publisher's `node`, of a type it
        allows, with the same constant; a nested model is checked against the nested node."""
        node, path = resolve(node if node is not None else load(schema), schema)
        mine = model.model_json_schema()["properties"]
        for name in model.model_fields:
            with self.subTest(model=model.__name__, field=name):
                self.assertIn(name, node.get("properties", {}), schema.name)
                theirs = node["properties"][name]
                own, published = types(mine[name], None), types(theirs, path)
                self.assertTrue(
                    own & published,
                    f"{name}: uske reads {own}, {schema.name} writes {published}",
                )
                if "const" in mine[name]:
                    self.assertEqual(
                        mine[name]["const"], resolve(theirs, path)[0].get("const")
                    )
                for inner_model in nested(model, name):
                    inner, inner_path = resolve(theirs, path)
                    if "items" in inner:
                        inner, inner_path = resolve(inner["items"], inner_path)
                    self.assertReads(inner_model, inner_path, inner)


class Knock(Contract):
    def test_reconcile_plan(self):
        self.assertReads(
            gate.ReconcilePlan, CONTRACTS / "knock/reconcile-plan.schema.json"
        )

    def test_applied_operations(self):
        self.assertReads(
            gate.AppliedOperations, CONTRACTS / "knock/applied-operations.schema.json"
        )

    def test_staged_rebuilds(self):
        self.assertReads(
            gate.StagedRebuilds, CONTRACTS / "knock/staged-rebuilds.schema.json"
        )

    def test_signed_verdicts(self):
        self.assertReads(
            standing.SignedVerdicts, CONTRACTS / "knock/signed-verdicts.schema.json"
        )

    def test_the_rejudgments_uske_writes(self):
        """knock refuses a field it does not know: every one written is published."""
        schema = CONTRACTS / "knock/rejudgments.schema.json"
        image = standing.Placed(
            "sha256:p", "r.example/app", "sha256:s", "sha256:s", None
        )
        decision = {"state": "rejected"}
        written = standing.rejudgments([(standing.Verdict(image, decision), "e.json")])

        def check(value: dict, node: dict, path: Path) -> None:
            node, path = resolve(node, path)
            self.assertLessEqual(set(value), set(node["properties"]))
            self.assertLessEqual(set(node.get("required", [])), set(value))
            for name, inner in value.items():
                theirs, where = resolve(node["properties"][name], path)
                if "const" in theirs:
                    self.assertEqual(inner, theirs["const"])
                if "enum" in theirs:
                    self.assertIn(inner, theirs["enum"])
                if isinstance(inner, dict):
                    check(inner, theirs, where)
                for item in inner if isinstance(inner, list) else []:
                    check(item, theirs["items"], where)

        check(written, load(schema), schema)

    def test_coverage_report(self):
        # each branch of uske's union is checked against knock's one CoverageOutcome
        self.assertReads(
            dtsync.CoverageReport, CONTRACTS / "knock/coverage-report.schema.json"
        )

    def test_mirror_policy(self):
        self.assertReads(
            policies.MirrorPolicy, CONTRACTS / "knock/mirror-policy.schema.json"
        )

    def test_usage_oracle_answer(self):
        self.assertReads(
            census.OracleAnswer, CONTRACTS / "knock/usage-oracle-answer.schema.json"
        )


class Regis(Contract):
    def test_report(self):
        self.assertReads(outcomes.Report, CONTRACTS / "regis/report/report.schema.json")

    def test_playbook(self):
        self.assertReads(
            playbooks.Playbook,
            CONTRACTS / "regis/playbook/v1alpha1/playbook.schema.json",
        )


if __name__ == "__main__":
    unittest.main()
