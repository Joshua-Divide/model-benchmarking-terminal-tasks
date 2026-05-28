# harbor-task pg-explain-cost-analyzer
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(os.environ.get("TASK_ROOT", Path(__file__).resolve().parents[1]))


def analyze(tmp_path: Path, payload: dict) -> dict:
    src = tmp_path / "p.json"
    dst = tmp_path / "p_out.json"
    src.write_text(json.dumps(payload), encoding="utf-8")
    sys.path.insert(0, str(ROOT))
    try:
        from pgcost import analyze as mod
        rc = mod.main([str(src), str(dst)])
    finally:
        try:
            sys.path.remove(str(ROOT))
        except ValueError:
            pass
    assert rc == 0
    return json.loads(dst.read_text(encoding="utf-8"))


def node(node_type, total_cost, plan_rows=0, actual_rows=0, parallel=False, workers=0, plans=None):
    return {
        "Node Type": node_type,
        "Total Cost": float(total_cost),
        "Plan Rows": plan_rows,
        "Actual Rows": actual_rows,
        "Parallel Aware": parallel,
        "Workers Planned": workers,
        "Plans": list(plans or []),
    }


def envelope(plan, blowup=5.0, hot=50.0):
    return {"plan": plan, "thresholds": {"row_blowup_factor": blowup, "hot_cost_pct": hot}}


def test_output_shape(tmp_path: Path) -> None:
    out = analyze(tmp_path, envelope(node("X", 1.0)))
    expected = {"total_cost", "subtree_total_adjusted", "max_depth", "blowups", "hot_nodes", "errors", "valid"}
    assert set(out) == expected


def test_leaf_only_total_equals_self(tmp_path: Path) -> None:
    out = analyze(tmp_path, envelope(node("Seq Scan", 42.0)))
    assert out["total_cost"] == 42.0
    assert out["subtree_total_adjusted"] == 42.0
    assert out["max_depth"] == 0


def test_self_cost_subtracts_children(tmp_path: Path) -> None:
    plan = node("Limit", 100.0, plans=[node("Seq Scan", 80.0)])
    out = analyze(tmp_path, envelope(plan, hot=10.0))
    # Limit self_cost = 20.0, Seq Scan self_cost = 80.0, adjusted total = 100.0
    assert out["subtree_total_adjusted"] == 100.0
    hot_types = [h["node_type"] for h in out["hot_nodes"]]
    assert "Seq Scan" in hot_types


def test_max_depth_reflects_deepest_node(tmp_path: Path) -> None:
    plan = node("A", 100.0, plans=[node("B", 80.0, plans=[node("C", 60.0)])])
    out = analyze(tmp_path, envelope(plan))
    assert out["max_depth"] == 2


def test_row_blowup_threshold(tmp_path: Path) -> None:
    plan = node("Seq Scan", 100.0, plan_rows=100, actual_rows=600)
    out = analyze(tmp_path, envelope(plan, blowup=5.0))
    [b] = out["blowups"]
    assert b["ratio"] == 6.0
    assert b["node_type"] == "Seq Scan"


def test_row_blowup_below_threshold_is_not_flagged(tmp_path: Path) -> None:
    plan = node("Seq Scan", 100.0, plan_rows=100, actual_rows=400)
    out = analyze(tmp_path, envelope(plan, blowup=5.0))
    assert out["blowups"] == []


def test_parallel_aware_divides_self_cost(tmp_path: Path) -> None:
    plan = node("X", 100.0, parallel=True, workers=3)
    out = analyze(tmp_path, envelope(plan))
    # self_cost = 100 / (3+1) = 25
    assert out["subtree_total_adjusted"] == 25.0


def test_hot_node_uses_root_adjusted_subtree_as_denominator(tmp_path: Path) -> None:
    plan = node("Limit", 100.0, plans=[
        node("Seq Scan", 90.0),  # self = 90
    ])
    out = analyze(tmp_path, envelope(plan, hot=80.0))
    # subtree_total_adjusted = 100; share_pct for Seq Scan = 90.0
    hot_types = [h["node_type"] for h in out["hot_nodes"]]
    assert "Seq Scan" in hot_types
    # Limit has self=10, share=10% — not hot
    assert "Limit" not in hot_types


def test_negative_cost_emits_error(tmp_path: Path) -> None:
    out = analyze(tmp_path, envelope(node("X", -1.0)))
    assert any(e["kind"] == "negative_cost" for e in out["errors"])
    assert out["valid"] is False


def test_child_exceeds_parent_total_emits_error(tmp_path: Path) -> None:
    plan = node("Parent", 10.0, plans=[node("Child", 20.0)])
    out = analyze(tmp_path, envelope(plan))
    assert any(e["kind"] == "child_exceeds_parent_total" for e in out["errors"])


def test_blowups_ordered_by_descending_ratio(tmp_path: Path) -> None:
    plan = node("R", 100.0, plans=[
        node("A", 30.0, plan_rows=100, actual_rows=600),
        node("B", 30.0, plan_rows=100, actual_rows=1000),
    ])
    out = analyze(tmp_path, envelope(plan, blowup=5.0))
    ratios = [b["ratio"] for b in out["blowups"]]
    assert ratios == sorted(ratios, reverse=True)


def test_path_contains_node_types_root_to_leaf(tmp_path: Path) -> None:
    plan = node("Limit", 100.0, plans=[node("Sort", 80.0, plans=[node("Seq Scan", 60.0, plan_rows=10, actual_rows=100)])])
    out = analyze(tmp_path, envelope(plan, blowup=5.0))
    [b] = out["blowups"]
    assert b["path"] == ["Limit", "Sort", "Seq Scan"]
