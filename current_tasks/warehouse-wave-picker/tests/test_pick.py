# harbor-task warehouse-wave-picker
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(os.environ.get("TASK_ROOT", Path(__file__).resolve().parents[1]))


def line(sku: str, qty: int, zone: str) -> dict:
    return {"sku": sku, "qty": qty, "zone": zone}


def order(oid: str, priority: int, hour: int, lines: list[dict]) -> dict:
    return {"id": oid, "priority": priority, "deadline": f"2026-05-21T{hour:02d}:00:00Z", "lines": lines}


def picker(pid: str, zones: list[str], units: int, lines_: int) -> dict:
    return {"id": pid, "zones": zones, "capacity_units": units, "max_lines": lines_}


def run_pick(tmp_path: Path, payload: dict) -> dict:
    inp = tmp_path / "in.json"
    out = tmp_path / "out.json"
    inp.write_text(json.dumps(payload), encoding="utf-8")
    proc = subprocess.run([sys.executable, "-m", "wavepicker.pick", str(inp), str(out)], cwd=ROOT, env={**os.environ, "PYTHONPATH": str(ROOT)}, text=True, capture_output=True, check=False)
    assert proc.returncode == 0, proc.stderr
    return json.loads(out.read_text(encoding="utf-8"))


def payload(orders: list[dict], pickers: list[dict]) -> dict:
    return {"now": "2026-05-21T09:00:00Z", "orders": orders, "pickers": pickers}


def test_single_feasible_order_creates_wave(tmp_path: Path) -> None:
    out = run_pick(tmp_path, payload([order("O1", 2, 12, [line("S", 3, "A")])], [picker("P1", ["A"], 10, 2)]))
    assert out["waves"] == [{"picker": "P1", "orders": ["O1"], "units": 3, "lines": 1, "zones": ["A"], "score": 2303}]
    assert out["summary"]["assigned_orders"] == 1


def test_unsupported_zone_reason(tmp_path: Path) -> None:
    out = run_pick(tmp_path, payload([order("O1", 1, 12, [line("S", 1, "Z")])], [picker("P1", ["A"], 10, 2)]))
    assert out["unassigned"] == [{"order": "O1", "reason": "unsupported_zone"}]


def test_too_large_reason_for_units_or_lines(tmp_path: Path) -> None:
    orders = [order("O1", 1, 12, [line("S1", 9, "A")]), order("O2", 1, 12, [line("S1", 1, "A"), line("S2", 1, "A"), line("S3", 1, "A")])]
    out = run_pick(tmp_path, payload(orders, [picker("P1", ["A"], 5, 2)]))
    assert out["unassigned"] == [{"order": "O1", "reason": "too_large"}, {"order": "O2", "reason": "too_large"}]


def test_capacity_is_enforced_across_multiple_orders(tmp_path: Path) -> None:
    orders = [order("O1", 2, 12, [line("A", 6, "A")]), order("O2", 2, 12, [line("B", 6, "A")])]
    out = run_pick(tmp_path, payload(orders, [picker("P1", ["A"], 10, 3)]))
    assert out["summary"]["assigned_orders"] == 1
    assert out["unassigned"][0]["reason"] == "not_selected"


def test_line_limit_is_enforced(tmp_path: Path) -> None:
    orders = [order("O1", 1, 12, [line("A", 1, "A"), line("B", 1, "A")]), order("O2", 5, 12, [line("C", 1, "A")])]
    out = run_pick(tmp_path, payload(orders, [picker("P1", ["A"], 10, 2)]))
    assert out["waves"][0]["orders"] == ["O2"]


def test_global_optimum_beats_greedy_large_order(tmp_path: Path) -> None:
    orders = [order("BIG", 5, 12, [line("B", 10, "A")]), order("S1", 3, 12, [line("S1", 5, "A")]), order("S2", 3, 12, [line("S2", 5, "A")])]
    out = run_pick(tmp_path, payload(orders, [picker("P1", ["A"], 10, 4)]))
    assert out["waves"][0]["orders"] == ["S1", "S2"]
    assert out["summary"]["total_score"] > 5000


def test_deadline_urgency_changes_score(tmp_path: Path) -> None:
    orders = [order("LATE", 1, 8, [line("L", 1, "A")]), order("FUTURE", 1, 17, [line("F", 1, "A")])]
    out = run_pick(tmp_path, payload(orders, [picker("P1", ["A"], 1, 1)]))
    assert out["waves"][0]["orders"] == ["LATE"]
    assert out["waves"][0]["score"] == 1541


def test_multiple_pickers_assign_shared_orders_once(tmp_path: Path) -> None:
    orders = [order("O1", 2, 12, [line("S", 4, "A")]), order("O2", 2, 12, [line("T", 4, "B")])]
    out = run_pick(tmp_path, payload(orders, [picker("P1", ["A", "B"], 8, 4), picker("P2", ["B"], 8, 4)]))
    assigned = [oid for wave in out["waves"] for oid in wave["orders"]]
    assert sorted(assigned) == ["O1", "O2"]
    assert len(assigned) == len(set(assigned))


def test_tie_break_prefers_more_orders_then_lower_units(tmp_path: Path) -> None:
    orders = [order("A", 1, 12, [line("A", 5, "A")]), order("B", 1, 12, [line("B", 2, "A")]), order("C", 1, 12, [line("C", 3, "A")])]
    out = run_pick(tmp_path, payload(orders, [picker("P1", ["A"], 5, 5)]))
    assert out["waves"][0]["orders"] == ["B", "C"]


def test_waves_and_zones_are_sorted(tmp_path: Path) -> None:
    orders = [order("O2", 2, 12, [line("B", 1, "B")]), order("O1", 2, 12, [line("A", 1, "A"), line("B", 1, "B")])]
    out = run_pick(tmp_path, payload(orders, [picker("P2", ["B"], 10, 2), picker("P1", ["A", "B"], 2, 3)]))
    assert [wave["picker"] for wave in out["waves"]] == ["P1", "P2"]
    assert out["waves"][0]["zones"] == ["A", "B"]


def test_duplicate_order_exits_two_without_output(tmp_path: Path) -> None:
    inp = tmp_path / "in.json"
    out = tmp_path / "out.json"
    data = payload([order("O1", 1, 12, [line("S", 1, "A")]), order("O1", 1, 12, [line("T", 1, "A")])], [picker("P1", ["A"], 10, 2)])
    inp.write_text(json.dumps(data), encoding="utf-8")
    proc = subprocess.run([sys.executable, "-m", "wavepicker.pick", str(inp), str(out)], cwd=ROOT, env={**os.environ, "PYTHONPATH": str(ROOT)}, check=False)
    assert proc.returncode == 2
    assert not out.exists()
