from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(os.environ.get("TASK_ROOT", Path(__file__).resolve().parents[1]))


def run_norm(tmp_path: Path, payload: dict) -> dict:
    src = tmp_path / "in.json"
    dst = tmp_path / "out.json"
    src.write_text(json.dumps(payload), encoding="utf-8")
    sys.path.insert(0, str(ROOT))
    try:
        from unitnorm import normalize
        rc = normalize.main([str(src), str(dst)])
    finally:
        try:
            sys.path.remove(str(ROOT))
        except ValueError:
            pass
    assert rc == 0
    return json.loads(dst.read_text(encoding="utf-8"))


def qty(id_, value, unit):
    return {"id": id_, "value": value, "unit": unit}


def test_output_shape(tmp_path: Path) -> None:
    out = run_norm(tmp_path, {"quantities": [], "comparisons": []})
    assert set(out) == {"quantities", "comparisons", "errors", "valid"}


def test_newton_matches_base_dimensions(tmp_path: Path) -> None:
    out = run_norm(tmp_path, {"quantities": [qty("f", 12, "kg*m/s^2")]})
    q = out["quantities"][0]
    assert q["factor"] == 1.0
    assert q["si_value"] == 12.0
    assert q["dimension"] == {"M": 1, "L": 1, "T": -2}
    assert q["canonical"] == "kg*m*s^-2"


def test_derived_pascal_with_prefix(tmp_path: Path) -> None:
    out = run_norm(tmp_path, {"quantities": [qty("p", 3.5, "kPa")]})
    q = out["quantities"][0]
    assert q["factor"] == 1000.0
    assert q["si_value"] == 3500.0
    assert q["dimension"] == {"M": 1, "L": -1, "T": -2}


def test_centimeter_power_factor(tmp_path: Path) -> None:
    out = run_norm(tmp_path, {"quantities": [qty("area", 2, "cm^2")]})
    assert out["quantities"][0]["factor"] == 0.0001
    assert out["quantities"][0]["dimension"] == {"L": 2}


def test_parentheses_and_division_associativity(tmp_path: Path) -> None:
    out = run_norm(tmp_path, {"quantities": [qty("x", 1, "kg/(m*s^2)"), qty("y", 1, "kg/m/s^2")]})
    dims = [q["dimension"] for q in out["quantities"]]
    assert dims == [{"M": 1, "L": -1, "T": -2}, {"M": 1, "L": -1, "T": -2}]


def test_liter_conversion_to_cubic_meter(tmp_path: Path) -> None:
    out = run_norm(tmp_path, {"quantities": [qty("v", 2, "L")]})
    assert out["quantities"][0]["factor"] == 0.001
    assert out["quantities"][0]["dimension"] == {"L": 3}


def test_dimensionless_radian_per_radian(tmp_path: Path) -> None:
    out = run_norm(tmp_path, {"quantities": [qty("r", 5, "rad/rad")]})
    assert out["quantities"][0]["dimension"] == {}
    assert out["quantities"][0]["canonical"] == "1"


def test_comparison_compatible_reports_factor_ratio(tmp_path: Path) -> None:
    payload = {"quantities": [], "comparisons": [{"id": "same", "left": "N", "right": "kg*m/s^2"}]}
    out = run_norm(tmp_path, payload)
    assert out["comparisons"] == [{"id": "same", "compatible": True, "factor_ratio": 1.0}]


def test_comparison_incompatible(tmp_path: Path) -> None:
    payload = {"quantities": [], "comparisons": [{"id": "bad", "left": "N", "right": "J"}]}
    out = run_norm(tmp_path, payload)
    assert out["comparisons"][0]["compatible"] is False
    assert out["comparisons"][0]["factor_ratio"] is None


def test_unknown_unit_emits_error(tmp_path: Path) -> None:
    out = run_norm(tmp_path, {"quantities": [qty("x", 1, "smoot")]})
    assert out["errors"][0]["kind"] == "unknown_unit"


def test_affine_temperature_unit_is_rejected(tmp_path: Path) -> None:
    out = run_norm(tmp_path, {"quantities": [qty("t", 1, "degC")]})
    assert out["errors"][0]["kind"] == "affine_unit"


def test_invalid_syntax_emits_error(tmp_path: Path) -> None:
    out = run_norm(tmp_path, {"quantities": [qty("x", 1, "kg//s")]})
    assert out["errors"][0]["kind"] == "invalid_syntax"


def test_record_order_is_preserved(tmp_path: Path) -> None:
    out = run_norm(tmp_path, {"quantities": [qty("b", 1, "s"), qty("a", 1, "m")]})
    assert [q["id"] for q in out["quantities"]] == ["b", "a"]
