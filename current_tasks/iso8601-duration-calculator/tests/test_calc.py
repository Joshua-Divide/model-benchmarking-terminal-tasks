# harbor-task iso8601-duration-calculator
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(os.environ.get("TASK_ROOT", Path(__file__).resolve().parents[1]))


def run_calc(tmp_path: Path, payload: dict) -> dict:
    src = tmp_path / "d.json"
    dst = tmp_path / "d_out.json"
    src.write_text(json.dumps(payload), encoding="utf-8")
    sys.path.insert(0, str(ROOT))
    try:
        from isodur import calc
        rc = calc.main([str(src), str(dst)])
    finally:
        try:
            sys.path.remove(str(ROOT))
        except ValueError:
            pass
    assert rc == 0
    return json.loads(dst.read_text(encoding="utf-8"))


def add_op(id_, anchor, duration):
    return {"id": id_, "op": "add", "anchor": anchor, "duration": duration}


def sub_op(id_, anchor, duration):
    return {"id": id_, "op": "subtract", "anchor": anchor, "duration": duration}


def cmp_op(id_, a, b):
    return {"id": id_, "op": "compare", "a": a, "b": b}


def envelope(ops):
    return {"operations": list(ops)}


def test_output_shape(tmp_path: Path) -> None:
    out = run_calc(tmp_path, envelope([]))
    assert set(out) == {"results", "errors", "valid"}


def test_simple_add_pt1h(tmp_path: Path) -> None:
    out = run_calc(tmp_path, envelope([add_op("x", "2024-01-01T00:00:00Z", "PT1H")]))
    [r] = out["results"]
    assert r["result"] == "2024-01-01T01:00:00Z"


def test_add_p1d_increments_day(tmp_path: Path) -> None:
    out = run_calc(tmp_path, envelope([add_op("x", "2024-01-01T00:00:00Z", "P1D")]))
    [r] = out["results"]
    assert r["result"] == "2024-01-02T00:00:00Z"


def test_p1m_from_jan_31_clamps_to_february_end(tmp_path: Path) -> None:
    out = run_calc(tmp_path, envelope([add_op("x", "2024-01-31T00:00:00Z", "P1M")]))
    [r] = out["results"]
    assert r["result"] == "2024-02-29T00:00:00Z"


def test_subtract_p1m_from_mar_31_clamps(tmp_path: Path) -> None:
    out = run_calc(tmp_path, envelope([sub_op("x", "2024-03-31T00:00:00Z", "P1M")]))
    [r] = out["results"]
    assert r["result"] == "2024-02-29T00:00:00Z"


def test_compare_pure_time_pt24h_equals_p1d(tmp_path: Path) -> None:
    out = run_calc(tmp_path, envelope([cmp_op("x", "P1D", "PT24H")]))
    [r] = out["results"]
    assert r["result"] == "equal"


def test_compare_with_calendar_returns_incomparable(tmp_path: Path) -> None:
    out = run_calc(tmp_path, envelope([cmp_op("x", "P1M", "PT720H")]))
    [r] = out["results"]
    assert r["result"] == "incomparable"


def test_invalid_duration_emits_error(tmp_path: Path) -> None:
    out = run_calc(tmp_path, envelope([add_op("x", "2024-01-01T00:00:00Z", "PNotADuration")]))
    assert out["results"] == []
    assert any(e["kind"] == "invalid_duration" for e in out["errors"])


def test_invalid_anchor_emits_error(tmp_path: Path) -> None:
    out = run_calc(tmp_path, envelope([add_op("x", "not-a-date", "P1D")]))
    assert out["results"] == []
    assert any(e["kind"] == "invalid_anchor" for e in out["errors"])


def test_unknown_op_emits_error(tmp_path: Path) -> None:
    op = {"id": "x", "op": "negate", "anchor": "2024-01-01T00:00:00Z", "duration": "P1D"}
    out = run_calc(tmp_path, envelope([op]))
    assert any(e["kind"] == "unknown_op" for e in out["errors"])


def test_minutes_vs_months_ambiguity_in_duration(tmp_path: Path) -> None:
    # PT1M = 1 minute; P1M = 1 month
    out = run_calc(tmp_path, envelope([
        add_op("min", "2024-01-15T00:00:00Z", "PT1M"),
        add_op("mon", "2024-01-15T00:00:00Z", "P1M"),
    ]))
    by_id = {r["id"]: r for r in out["results"]}
    assert by_id["min"]["result"] == "2024-01-15T00:01:00Z"
    assert by_id["mon"]["result"] == "2024-02-15T00:00:00Z"


def test_results_match_operations_order(tmp_path: Path) -> None:
    ops = [
        add_op("c", "2024-01-01T00:00:00Z", "P1D"),
        add_op("a", "2024-01-01T00:00:00Z", "P1D"),
        add_op("b", "2024-01-01T00:00:00Z", "P1D"),
    ]
    out = run_calc(tmp_path, envelope(ops))
    assert [r["id"] for r in out["results"]] == ["c", "a", "b"]
