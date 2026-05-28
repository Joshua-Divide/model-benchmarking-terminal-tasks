# harbor-task rego-policy-evaluator
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(os.environ.get("TASK_ROOT", Path(__file__).resolve().parents[1]))


def evaluate(tmp_path: Path, payload: dict) -> dict:
    src = tmp_path / "p.json"
    dst = tmp_path / "p_out.json"
    src.write_text(json.dumps(payload), encoding="utf-8")
    sys.path.insert(0, str(ROOT))
    try:
        from regopol import eval as e
        rc = e.main([str(src), str(dst)])
    finally:
        try:
            sys.path.remove(str(ROOT))
        except ValueError:
            pass
    assert rc == 0
    return json.loads(dst.read_text(encoding="utf-8"))


def rule_bool(name, body, default=False):
    return {"name": name, "kind": "boolean", "default": default, "body": list(body)}


def rule_set(name, value_path, body):
    return {"name": name, "kind": "partial_set", "value_path": value_path, "body": list(body)}


def pack(rules, input_=None, data=None):
    return {
        "data": dict(data or {}),
        "input": dict(input_ or {}),
        "rules": list(rules),
    }


def test_output_shape(tmp_path: Path) -> None:
    out = evaluate(tmp_path, pack([]))
    assert set(out) == {"evaluations", "errors", "valid"}


def test_boolean_rule_with_all_conditions_true_fires(tmp_path: Path) -> None:
    rules = [rule_bool("allow", [
        {"op": "equals", "lhs_path": "input.role", "rhs_literal": "admin"},
        {"op": "equals", "lhs_path": "input.action", "rhs_literal": "delete"},
    ])]
    out = evaluate(tmp_path, pack(rules, input_={"role": "admin", "action": "delete"}))
    assert out["evaluations"]["allow"] is True


def test_boolean_rule_with_one_condition_false_uses_default(tmp_path: Path) -> None:
    rules = [rule_bool("allow", [
        {"op": "equals", "lhs_path": "input.role", "rhs_literal": "admin"},
        {"op": "equals", "lhs_path": "input.action", "rhs_literal": "delete"},
    ], default=False)]
    out = evaluate(tmp_path, pack(rules, input_={"role": "user", "action": "delete"}))
    assert out["evaluations"]["allow"] is False


def test_default_value_is_returned_when_no_rule_fires(tmp_path: Path) -> None:
    rules = [rule_bool("allow", [
        {"op": "equals", "lhs_path": "input.x", "rhs_literal": "nope"},
    ], default=True)]
    out = evaluate(tmp_path, pack(rules, input_={"x": "actual"}))
    # Body false → use default
    assert out["evaluations"]["allow"] is True


def test_or_semantics_across_two_boolean_rules_with_same_name(tmp_path: Path) -> None:
    rules = [
        rule_bool("deny", [
            {"op": "equals", "lhs_path": "input.role", "rhs_literal": "admin"},
        ]),
        rule_bool("deny", [
            {"op": "equals", "lhs_path": "input.role", "rhs_literal": "guest"},
        ]),
    ]
    out = evaluate(tmp_path, pack(rules, input_={"role": "guest"}))
    assert out["evaluations"]["deny"] is True


def test_partial_set_collects_values_from_multiple_firing_rules(tmp_path: Path) -> None:
    rules = [
        rule_set("deny_reasons", "input.user", [
            {"op": "equals", "lhs_path": "input.user", "rhs_literal": "alice"},
        ]),
        rule_set("deny_reasons", "input.user", [
            {"op": "exists", "path": "input.user"},
        ]),
    ]
    out = evaluate(tmp_path, pack(rules, input_={"user": "alice"}))
    assert out["evaluations"]["deny_reasons"] == ["alice"]  # deduped


def test_in_set_and_exists_operators(tmp_path: Path) -> None:
    rules = [rule_bool("ok", [
        {"op": "in_set", "value_path": "input.action", "set_literal": ["read", "write"]},
        {"op": "exists", "path": "data.users.alice"},
    ])]
    out = evaluate(tmp_path, pack(rules, input_={"action": "write"}, data={"users": {"alice": {}}}))
    assert out["evaluations"]["ok"] is True


def test_undefined_path_makes_condition_false_not_error(tmp_path: Path) -> None:
    rules = [rule_bool("ok", [
        {"op": "equals", "lhs_path": "input.missing.deep", "rhs_literal": 1},
    ])]
    out = evaluate(tmp_path, pack(rules, input_={}))
    assert out["evaluations"]["ok"] is False
    assert out["errors"] == []


def test_regex_match_succeeds_when_string_matches(tmp_path: Path) -> None:
    rules = [rule_bool("ok", [
        {"op": "regex_match", "path": "input.email", "pattern": r"@example\.com$"},
    ])]
    out = evaluate(tmp_path, pack(rules, input_={"email": "x@example.com"}))
    assert out["evaluations"]["ok"] is True


def test_invalid_op_emits_error(tmp_path: Path) -> None:
    rules = [rule_bool("ok", [
        {"op": "frobnicate", "lhs_path": "input.x", "rhs_literal": 1},
    ])]
    out = evaluate(tmp_path, pack(rules, input_={"x": 1}))
    assert any(e["kind"] == "invalid_op" for e in out["errors"])


def test_kind_collision_drops_name(tmp_path: Path) -> None:
    rules = [
        rule_bool("dual", [{"op": "exists", "path": "input.x"}]),
        rule_set("dual", "input.x", [{"op": "exists", "path": "input.x"}]),
    ]
    out = evaluate(tmp_path, pack(rules, input_={"x": 1}))
    assert "dual" not in out["evaluations"]
    assert any(e["kind"] == "kind_collision" for e in out["errors"])


def test_greater_than_with_numeric_threshold(tmp_path: Path) -> None:
    rules = [rule_bool("high", [
        {"op": "greater_than", "lhs_path": "input.score", "rhs_literal": 80},
    ])]
    out = evaluate(tmp_path, pack(rules, input_={"score": 90}))
    assert out["evaluations"]["high"] is True
