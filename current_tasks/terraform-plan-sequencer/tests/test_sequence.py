# harbor-task terraform-plan-sequencer
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(os.environ.get("TASK_ROOT", Path(__file__).resolve().parents[1]))


def execute(tmp_path: Path, payload: dict) -> dict:
    src = tmp_path / "plan.json"
    dst = tmp_path / "out.json"
    src.write_text(json.dumps(payload), encoding="utf-8")
    sys.path.insert(0, str(ROOT))
    try:
        from tfseq import sequence
        rc = sequence.main([str(src), str(dst)])
    finally:
        try:
            sys.path.remove(str(ROOT))
        except ValueError:
            pass
    assert rc == 0, f"exit code {rc}"
    return json.loads(dst.read_text(encoding="utf-8"))


def res(address, action, depends_on=None, references=None, create_before_destroy=False, triggers_replace=None):
    return {
        "address": address,
        "action": action,
        "depends_on": list(depends_on or []),
        "references": list(references or []),
        "create_before_destroy": create_before_destroy,
        "triggers_replace": list(triggers_replace or []),
    }


def shape(resources):
    return {"resources": list(resources)}


def step_pairs(steps):
    return [[(op["address"], op["op"]) for op in step] for step in steps]


def test_output_shape_is_exactly_steps_cascaded_errors_valid(tmp_path: Path) -> None:
    out = execute(tmp_path, shape([res("a", "create")]))
    assert set(out) == {"steps", "cascaded_replaces", "errors", "valid"}


def test_single_create_emits_one_wave(tmp_path: Path) -> None:
    out = execute(tmp_path, shape([res("a", "create")]))
    assert step_pairs(out["steps"]) == [[("a", "create")]]
    assert out["valid"] is True


def test_dependency_orders_b_after_a(tmp_path: Path) -> None:
    out = execute(tmp_path, shape([res("b", "create", depends_on=["a"]), res("a", "create")]))
    assert step_pairs(out["steps"]) == [[("a", "create")], [("b", "create")]]


def test_references_act_as_dependencies(tmp_path: Path) -> None:
    out = execute(tmp_path, shape([res("b", "create", references=["a"]), res("a", "create")]))
    assert step_pairs(out["steps"]) == [[("a", "create")], [("b", "create")]]


def test_independent_resources_run_in_parallel_one_wave(tmp_path: Path) -> None:
    out = execute(tmp_path, shape([res("a", "create"), res("b", "create"), res("c", "create")]))
    assert len(out["steps"]) == 1
    assert sorted(op["address"] for op in out["steps"][0]) == ["a", "b", "c"]


def test_replace_with_create_before_destroy_orders_create_first(tmp_path: Path) -> None:
    out = execute(tmp_path, shape([res("a", "replace", create_before_destroy=True)]))
    steps = step_pairs(out["steps"])
    # create must appear in an earlier step than delete
    create_step = next(i for i, st in enumerate(steps) if ("a", "create") in st)
    delete_step = next(i for i, st in enumerate(steps) if ("a", "delete") in st)
    assert create_step < delete_step


def test_replace_with_destroy_before_create_orders_delete_first(tmp_path: Path) -> None:
    out = execute(tmp_path, shape([res("a", "replace", create_before_destroy=False)]))
    steps = step_pairs(out["steps"])
    create_step = next(i for i, st in enumerate(steps) if ("a", "create") in st)
    delete_step = next(i for i, st in enumerate(steps) if ("a", "delete") in st)
    assert delete_step < create_step


def test_triggers_replace_cascade_upgrades_target(tmp_path: Path) -> None:
    out = execute(tmp_path, shape([
        res("a", "replace", triggers_replace=["b"]),
        res("b", "update"),
    ]))
    assert "b" in out["cascaded_replaces"]
    addrs_with_delete = [op["address"] for step in out["steps"] for op in step if op["op"] == "delete"]
    assert "b" in addrs_with_delete


def test_triggers_replace_is_transitive(tmp_path: Path) -> None:
    out = execute(tmp_path, shape([
        res("a", "replace", triggers_replace=["b"]),
        res("b", "update", triggers_replace=["c"]),
        res("c", "update"),
    ]))
    assert "b" in out["cascaded_replaces"]
    assert "c" in out["cascaded_replaces"]


def test_cycle_yields_error_and_empty_steps(tmp_path: Path) -> None:
    out = execute(tmp_path, shape([
        res("a", "create", depends_on=["b"]),
        res("b", "create", depends_on=["a"]),
    ]))
    assert out["steps"] == []
    assert any(e["kind"] == "cycle" for e in out["errors"])
    assert out["valid"] is False


def test_unknown_dependency_is_flagged(tmp_path: Path) -> None:
    out = execute(tmp_path, shape([res("a", "create", depends_on=["ghost"])]))
    assert any(e["kind"] == "unknown_dependency" for e in out["errors"])
    assert out["steps"] == []


def test_duplicate_address_is_flagged(tmp_path: Path) -> None:
    out = execute(tmp_path, shape([res("a", "create"), res("a", "create")]))
    assert any(e["kind"] == "duplicate_address" for e in out["errors"])
    assert out["steps"] == []


def test_no_op_is_filtered_from_steps(tmp_path: Path) -> None:
    out = execute(tmp_path, shape([res("a", "no-op"), res("b", "create", depends_on=["a"])]))
    ops = [(op["address"], op["op"]) for step in out["steps"] for op in step]
    assert ("a", "no-op") not in ops
    assert ("a", "create") not in ops
    assert ("b", "create") in ops


def test_delete_order_is_reversed_relative_to_dependency(tmp_path: Path) -> None:
    out = execute(tmp_path, shape([
        res("a", "delete"),
        res("b", "delete", depends_on=["a"]),
    ]))
    steps = step_pairs(out["steps"])
    a_step = next(i for i, st in enumerate(steps) if ("a", "delete") in st)
    b_step = next(i for i, st in enumerate(steps) if ("b", "delete") in st)
    assert b_step < a_step
