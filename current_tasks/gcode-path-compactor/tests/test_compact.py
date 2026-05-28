# harbor-task gcode-path-compactor
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(os.environ.get("TASK_ROOT", Path(__file__).resolve().parents[1]))


def compact(tmp_path: Path, payload: dict) -> dict:
    src = tmp_path / "g.json"
    dst = tmp_path / "g_out.json"
    src.write_text(json.dumps(payload), encoding="utf-8")
    sys.path.insert(0, str(ROOT))
    try:
        from gcodec import compact as c
        rc = c.main([str(src), str(dst)])
    finally:
        try:
            sys.path.remove(str(ROOT))
        except ValueError:
            pass
    assert rc == 0
    return json.loads(dst.read_text(encoding="utf-8"))


def pkg(lines, collinear=0.5, radius=0.01):
    return {"lines": list(lines), "tolerance": {"collinear_deg": collinear, "radius_tol": radius}}


def test_output_shape(tmp_path: Path) -> None:
    out = compact(tmp_path, pkg([]))
    assert set(out) == {"compacted", "stats", "errors", "valid"}
    assert set(out["stats"]) == {"input_lines", "output_lines", "moves_merged", "arcs_validated"}


def test_single_g0_passes_through(tmp_path: Path) -> None:
    out = compact(tmp_path, pkg(["G0 X10 Y10"]))
    assert out["compacted"] == ["G0 X10 Y10"]
    assert out["stats"]["moves_merged"] == 0


def test_two_collinear_g1_become_one(tmp_path: Path) -> None:
    out = compact(tmp_path, pkg([
        "G0 X0 Y0",
        "G1 X10 Y0",
        "G1 X20 Y0",
    ]))
    g1_lines = [l for l in out["compacted"] if l.startswith("G1")]
    assert len(g1_lines) == 1
    assert "X20" in g1_lines[0]
    assert out["stats"]["moves_merged"] == 1


def test_two_noncollinear_g1_stay_separate(tmp_path: Path) -> None:
    out = compact(tmp_path, pkg([
        "G0 X0 Y0",
        "G1 X10 Y0",
        "G1 X10 Y10",
    ]))
    g1_lines = [l for l in out["compacted"] if l.startswith("G1")]
    assert len(g1_lines) == 2


def test_three_collinear_g1_collapse_to_one(tmp_path: Path) -> None:
    out = compact(tmp_path, pkg([
        "G0 X0 Y0",
        "G1 X10 Y0",
        "G1 X20 Y0",
        "G1 X30 Y0",
    ]))
    g1_lines = [l for l in out["compacted"] if l.startswith("G1")]
    assert len(g1_lines) == 1
    assert out["stats"]["moves_merged"] == 2


def test_modal_state_propagates(tmp_path: Path) -> None:
    # Second G1 omits Y; modal state should fill it as 0 from the first
    out = compact(tmp_path, pkg([
        "G0 X0 Y0",
        "G1 X10 Y0",
        "G1 X20",       # collinear: same Y=0
    ]))
    g1_lines = [l for l in out["compacted"] if l.startswith("G1")]
    assert len(g1_lines) == 1
    assert "Y0" in g1_lines[0]


def test_valid_arc_passes_radius_check(tmp_path: Path) -> None:
    out = compact(tmp_path, pkg([
        "G0 X0 Y0",
        "G2 X10 Y10 I10 J0",   # center (10,0), r_start=10, r_end=sqrt(0+100)=10
    ]))
    assert out["stats"]["arcs_validated"] == 1
    assert not any(e["kind"] == "arc_radius_mismatch" for e in out["errors"])


def test_arc_radius_mismatch_emits_error(tmp_path: Path) -> None:
    out = compact(tmp_path, pkg([
        "G0 X0 Y0",
        "G2 X20 Y0 I10 J0",     # center (10,0), r_start=10, r_end=10  (this passes — let me redo)
    ]))
    # Above is valid; need a bad one
    out = compact(tmp_path, pkg([
        "G0 X0 Y0",
        "G2 X30 Y0 I10 J0",     # center (10,0), r_start=10, r_end=20 → mismatch
    ]))
    assert any(e["kind"] == "arc_radius_mismatch" for e in out["errors"])


def test_unsupported_gcode_emits_error(tmp_path: Path) -> None:
    out = compact(tmp_path, pkg(["G17", "G1 X10 Y0"]))
    assert any(e["kind"] == "unsupported_gcode" for e in out["errors"])


def test_invalid_line_emits_error(tmp_path: Path) -> None:
    out = compact(tmp_path, pkg(["NOTGCODE 12 foo"]))
    assert any(e["kind"] == "invalid_line" for e in out["errors"])


def test_missing_modal_state_emits_error(tmp_path: Path) -> None:
    # First line is G1 without setting both X and Y
    out = compact(tmp_path, pkg(["G1 X10"]))
    assert any(e["kind"] == "missing_modal_state" for e in out["errors"])


def test_canonical_argument_order_in_output(tmp_path: Path) -> None:
    out = compact(tmp_path, pkg(["G1 Y20 X10 F100"]))
    # First line G1 — but no prior modal state → error? Let's set context first
    out = compact(tmp_path, pkg(["G0 X0 Y0", "G1 Y20 X10 F100"]))
    g1_lines = [l for l in out["compacted"] if l.startswith("G1")]
    assert g1_lines
    line = g1_lines[0]
    # X must come before Y must come before F
    xi = line.index("X")
    yi = line.index("Y")
    fi = line.index("F")
    assert xi < yi < fi
