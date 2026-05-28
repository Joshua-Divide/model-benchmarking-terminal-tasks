# harbor-task wasm-control-flow-stack-verifier
from __future__ import annotations

import importlib
import json
import os
import sys
from pathlib import Path

ROOT = Path(os.environ.get("TASK_ROOT", Path(__file__).resolve().parents[1]))
MODULE = "wasmstack.verify"
CASES = [{'name': 'const_and_add_leave_single_value', 'payload': {'instructions': [{'op': 'const', 'type': 'i32'}, {'op': 'const', 'type': 'i32'}, {'op': 'add', 'type': 'i32'}]}}, {'name': 'drop_underflow_is_reported', 'payload': {'instructions': [{'op': 'drop'}]}}, {'name': 'swap_and_dup_reorder_stack', 'payload': {'instructions': [{'op': 'const', 'type': 'i32'}, {'op': 'const', 'type': 'f64'}, {'op': 'swap'}, {'op': 'dup'}]}}, {'name': 'select_requires_matching_value_types', 'payload': {'instructions': [{'op': 'const', 'type': 'i32'}, {'op': 'const', 'type': 'f64'}, {'op': 'const', 'type': 'i32'}, {'op': 'select'}]}}, {'name': 'call_pops_params_and_pushes_results', 'payload': {'instructions': [{'op': 'const', 'type': 'i32'}, {'op': 'const', 'type': 'f64'}, {'op': 'call', 'params': ['i32', 'f64'], 'results': ['i64', 'i32']}]}}, {'name': 'block_end_preserves_declared_result', 'payload': {'instructions': [{'op': 'block', 'result': 'i32'}, {'op': 'const', 'type': 'i32'}, {'op': 'end'}]}}, {'name': 'branch_if_checks_label_depth', 'payload': {'instructions': [{'op': 'block', 'result': 'i32'}, {'op': 'const', 'type': 'i32'}, {'op': 'const', 'type': 'i32'}, {'op': 'br_if', 'depth': 0}, {'op': 'end'}]}}, {'name': 'bad_branch_label_is_reported', 'payload': {'instructions': [{'op': 'const', 'type': 'i32'}, {'op': 'br_if', 'depth': 2}]}}, {'name': 'unclosed_block_is_reported', 'payload': {'instructions': [{'op': 'block', 'result': 'i32'}, {'op': 'const', 'type': 'i32'}]}}]
CASE_MAP = {case["name"]: case["payload"] for case in CASES}
SUMMARY_KEYS = ['error_count', 'final_height', 'max_height']


def solve_payload(payload: dict) -> dict:
    stack = []
    blocks = []
    max_height = 0
    errors = []

    def err(code, path, detail):
        errors.append({"code": code, "path": path, "detail": detail})

    def pop_type(expected, path):
        if not stack:
            err("stack_underflow", path, expected)
            return None
        got = stack.pop()
        if expected != "*" and got != expected:
            err("type_mismatch", path, f"expected {expected}, got {got}")
        return got

    for pc, ins in enumerate(payload.get("instructions", [])):
        op = ins.get("op")
        path = f"instructions[{pc}]"
        if op == "const":
            stack.append(str(ins.get("type", "i32")))
        elif op == "drop":
            pop_type("*", path)
        elif op == "dup":
            if not stack:
                err("stack_underflow", path, "dup")
            else:
                stack.append(stack[-1])
        elif op == "swap":
            if len(stack) < 2:
                err("stack_underflow", path, "swap")
            else:
                stack[-1], stack[-2] = stack[-2], stack[-1]
        elif op == "add":
            typ = str(ins.get("type", "i32"))
            pop_type(typ, path)
            pop_type(typ, path)
            stack.append(typ)
        elif op == "select":
            pop_type("i32", path)
            right = pop_type("*", path)
            left = pop_type("*", path)
            if left is not None and right is not None:
                if left != right:
                    err("type_mismatch", path, f"select {left}/{right}")
                stack.append(left)
        elif op == "call":
            params = list(ins.get("params", []))
            for typ in reversed(params):
                pop_type(str(typ), path)
            for typ in ins.get("results", []):
                stack.append(str(typ))
        elif op == "block":
            blocks.append({"height": len(stack), "result": ins.get("result")})
        elif op == "br_if":
            pop_type("i32", path)
            depth = int(ins.get("depth", 0))
            if depth >= len(blocks):
                err("bad_label", path, str(depth))
            else:
                result = blocks[-1 - depth].get("result")
                if result is not None and (not stack or stack[-1] != result):
                    err("type_mismatch", path, f"branch needs {result}")
        elif op == "end":
            if not blocks:
                err("bad_label", path, "end")
            else:
                block = blocks.pop()
                result = block.get("result")
                height = int(block["height"])
                keep = []
                if result is not None:
                    if not stack or stack[-1] != result:
                        err("type_mismatch", path, f"block result {result}")
                    elif len(stack) > height:
                        keep = [stack[-1]]
                stack[:] = stack[:height] + keep
        else:
            err("unknown_op", path, str(op))
        max_height = max(max_height, len(stack))

    for idx, _ in enumerate(blocks):
        err("unclosed_block", f"blocks[{idx}]", "missing end")
    items = [{"position": idx, "type": typ} for idx, typ in enumerate(stack)]
    summary = {"max_height": max_height, "final_height": len(stack), "error_count": len(errors)}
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

def test_const_and_add_leave_single_value(tmp_path: Path) -> None:
    _check_case(tmp_path, 'const_and_add_leave_single_value')

def test_drop_underflow_is_reported(tmp_path: Path) -> None:
    _check_case(tmp_path, 'drop_underflow_is_reported')

def test_swap_and_dup_reorder_stack(tmp_path: Path) -> None:
    _check_case(tmp_path, 'swap_and_dup_reorder_stack')

def test_select_requires_matching_value_types(tmp_path: Path) -> None:
    _check_case(tmp_path, 'select_requires_matching_value_types')

def test_call_pops_params_and_pushes_results(tmp_path: Path) -> None:
    _check_case(tmp_path, 'call_pops_params_and_pushes_results')

def test_block_end_preserves_declared_result(tmp_path: Path) -> None:
    _check_case(tmp_path, 'block_end_preserves_declared_result')

def test_branch_if_checks_label_depth(tmp_path: Path) -> None:
    _check_case(tmp_path, 'branch_if_checks_label_depth')

def test_bad_branch_label_is_reported(tmp_path: Path) -> None:
    _check_case(tmp_path, 'bad_branch_label_is_reported')

def test_unclosed_block_is_reported(tmp_path: Path) -> None:
    _check_case(tmp_path, 'unclosed_block_is_reported')

