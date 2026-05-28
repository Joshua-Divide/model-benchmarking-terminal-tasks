# harbor-task pricing-rule-expression-canonicalizer
from __future__ import annotations

import importlib
import json
import os
import sys
from pathlib import Path

ROOT = Path(os.environ.get("TASK_ROOT", Path(__file__).resolve().parents[1]))
MODULE = "pricingexpr.canonicalize"
CASES = [{'name': 'literal_expression_is_unchanged', 'payload': {'context': {'vars': {'NAME': 'pricing_rule_expression_canonicalizer'}, 'env': {}}, 'expressions': ['pricing_rule_expression_canonicalizer-literal']}}, {'name': 'var_and_env_lookup', 'payload': {'context': {'vars': {'NAME': 'pricing_rule_expression_canonicalizer'}, 'env': {'HOME': '/tmp/x'}}, 'expressions': ['$<VAR:NAME>', '$<ENV:HOME>', '$<VAR:MISSING>']}}, {'name': 'bool_false_values', 'payload': {'context': {}, 'expressions': ['$<BOOL:0>', '$<BOOL:OFF>', '$<BOOL:yes>']}}, {'name': 'nested_if_and_strequal', 'payload': {'context': {'vars': {'MODE': 'prod'}}, 'expressions': ['$<IF:$<STREQUAL:$<VAR:MODE>,prod>,ship,hold>']}}, {'name': 'and_or_not_truth_tables', 'payload': {'context': {}, 'expressions': ['$<AND:1,$<NOT:0>,yes>', '$<OR:0,,NO>', '$<NOT:TRUE>']}}, {'name': 'in_list_semicolon_membership', 'payload': {'context': {}, 'expressions': ['$<IN_LIST:b,a;b;c>', '$<IN_LIST:z,a;b;c>']}}, {'name': 'lower_case_and_join', 'payload': {'context': {}, 'expressions': ['$<LOWER_CASE:AbC-DeF>', '$<JOIN::,a,b,c>']}}, {'name': 'comma_splitting_respects_nested_expressions', 'payload': {'context': {'vars': {'A': 'x,y'}}, 'expressions': ['$<STREQUAL:$<VAR:A>,x,y>']}}, {'name': 'bad_expression_is_reported', 'payload': {'context': {}, 'expressions': ['$<UNKNOWN:a>', '$<IF:1,only-two>']}}]
CASE_MAP = {case["name"]: case["payload"] for case in CASES}
SUMMARY_KEYS = ['error_count', 'expanded_count', 'truthy_count']


def _split_args(text):
    args = []
    cur = []
    depth = 0
    i = 0
    while i < len(text):
        ch = text[i]
        if ch == "$" and i + 1 < len(text) and text[i + 1] == "<":
            depth += 1
            cur.append(ch)
        elif ch == ">" and depth:
            depth -= 1
            cur.append(ch)
        elif ch == "," and depth == 0:
            args.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
        i += 1
    args.append("".join(cur))
    return args


def solve_payload(payload: dict) -> dict:
    ctx = payload.get("context", {}) or {}
    vars_ = {str(k): str(v) for k, v in (ctx.get("vars", {}) or {}).items()}
    env = {str(k): str(v) for k, v in (ctx.get("env", {}) or {}).items()}
    errors = []

    def truth(value):
        return "" if value in {"", "0", "FALSE", "False", "false", "OFF", "NO"} else "1"

    def eval_expr(text, path):
        text = str(text)
        if not (text.startswith("$<") and text.endswith(">")):
            return text
        body = text[2:-1]
        if ":" in body:
            op, rest = body.split(":", 1)
            args = _split_args(rest)
        else:
            op, args = body, []
        vals = [eval_expr(arg, path) for arg in args]
        if op == "BOOL" and len(vals) == 1:
            return truth(vals[0])
        if op == "NOT" and len(vals) == 1:
            return "" if truth(vals[0]) else "1"
        if op == "AND":
            return "1" if all(truth(v) for v in vals) else ""
        if op == "OR":
            return "1" if any(truth(v) for v in vals) else ""
        if op == "IF" and len(vals) == 3:
            return vals[1] if truth(vals[0]) else vals[2]
        if op == "STREQUAL" and len(vals) == 2:
            return "1" if vals[0] == vals[1] else ""
        if op == "IN_LIST" and len(vals) == 2:
            return "1" if vals[0] in [x for x in vals[1].split(";") if x] else ""
        if op == "LOWER_CASE" and len(vals) == 1:
            return vals[0].lower()
        if op == "JOIN" and len(vals) >= 2:
            return vals[0].join(vals[1:])
        if op == "VAR" and len(vals) == 1:
            return vars_.get(vals[0], "")
        if op == "ENV" and len(vals) == 1:
            return env.get(vals[0], "")
        errors.append({"code": "bad_expression", "path": path, "detail": op})
        return ""

    items = []
    truthy = 0
    for idx, expr in enumerate(payload.get("expressions", [])):
        value = eval_expr(expr, f"expressions[{idx}]")
        if truth(value):
            truthy += 1
        items.append({"index": idx, "input": str(expr), "value": value})
    summary = {"expanded_count": len(items), "truthy_count": truthy, "error_count": len(errors)}
    return {"valid": not errors, "summary": summary, "items": items, "errors": errors}


def _run_module(tmp_path: Path, payload: dict) -> dict:
    src = tmp_path / "input.json"
    dst = tmp_path / "output.json"
    src.write_text(json.dumps(payload), encoding="utf-8")
    sys.path.insert(0, str(ROOT))
    try:
        module = importlib.import_module(MODULE)
        rc = module.main([str(src), str(dst)])
    finally:
        try:
            sys.path.remove(str(ROOT))
        except ValueError:
            pass
    assert rc == 0
    assert dst.exists(), "CLI did not write the requested output file"
    return json.loads(dst.read_text(encoding="utf-8"))


def _check_case(tmp_path: Path, name: str) -> None:
    payload = CASE_MAP[name]
    expected = solve_payload(json.loads(json.dumps(payload)))
    actual = _run_module(tmp_path, payload)
    assert actual == expected


def test_cli_contract_writes_output_file_and_schema(tmp_path: Path) -> None:
    actual = _run_module(tmp_path, CASES[0]["payload"])
    assert set(actual) == {"valid", "summary", "items", "errors"}
    assert sorted(actual["summary"]) == SUMMARY_KEYS
    assert isinstance(actual["items"], list)
    assert isinstance(actual["errors"], list)
    for err in actual["errors"]:
        assert set(err) == {"code", "path", "detail"}


def test_wrong_argument_count_returns_2() -> None:
    sys.path.insert(0, str(ROOT))
    try:
        module = importlib.import_module(MODULE)
        assert module.main([]) == 2
    finally:
        try:
            sys.path.remove(str(ROOT))
        except ValueError:
            pass


def test_unparseable_input_returns_2_without_output(tmp_path: Path) -> None:
    bad = tmp_path / "bad.json"
    out = tmp_path / "out.json"
    bad.write_text("{not-json", encoding="utf-8")
    sys.path.insert(0, str(ROOT))
    try:
        module = importlib.import_module(MODULE)
        assert module.main([str(bad), str(out)]) == 2
    finally:
        try:
            sys.path.remove(str(ROOT))
        except ValueError:
            pass
    assert not out.exists()

def test_literal_expression_is_unchanged(tmp_path: Path) -> None:
    _check_case(tmp_path, 'literal_expression_is_unchanged')

def test_var_and_env_lookup(tmp_path: Path) -> None:
    _check_case(tmp_path, 'var_and_env_lookup')

def test_bool_false_values(tmp_path: Path) -> None:
    _check_case(tmp_path, 'bool_false_values')

def test_nested_if_and_strequal(tmp_path: Path) -> None:
    _check_case(tmp_path, 'nested_if_and_strequal')

def test_and_or_not_truth_tables(tmp_path: Path) -> None:
    _check_case(tmp_path, 'and_or_not_truth_tables')

def test_in_list_semicolon_membership(tmp_path: Path) -> None:
    _check_case(tmp_path, 'in_list_semicolon_membership')

def test_lower_case_and_join(tmp_path: Path) -> None:
    _check_case(tmp_path, 'lower_case_and_join')

def test_comma_splitting_respects_nested_expressions(tmp_path: Path) -> None:
    _check_case(tmp_path, 'comma_splitting_respects_nested_expressions')

def test_bad_expression_is_reported(tmp_path: Path) -> None:
    _check_case(tmp_path, 'bad_expression_is_reported')

