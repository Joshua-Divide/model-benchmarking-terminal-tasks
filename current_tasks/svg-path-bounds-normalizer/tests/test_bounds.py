# harbor-task svg-path-bounds-normalizer
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(os.environ.get("TASK_ROOT", Path(__file__).resolve().parents[1]))


def run_norm(tmp_path: Path, payload: dict) -> dict:
    inp = tmp_path / "in.json"
    out = tmp_path / "out.json"
    inp.write_text(json.dumps(payload), encoding="utf-8")
    proc = subprocess.run(
        [sys.executable, "-m", "svgpathnorm.bounds", str(inp), str(out)],
        cwd=ROOT,
        env={**os.environ, "PYTHONPATH": str(ROOT)},
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    return json.loads(out.read_text(encoding="utf-8"))


def assert_close(actual: float, expected: float, eps: float = 1e-6) -> None:
    assert abs(actual - expected) <= eps


def test_line_bounds_and_fit_with_padding(tmp_path: Path) -> None:
    out = run_norm(tmp_path, {"path": "M0 0 L10 0 L10 5 Z", "viewport": {"width": 100, "height": 80}, "padding": 10, "precision": 3})
    assert out["bounds"] == {"min_x": 0, "min_y": 0, "max_x": 10, "max_y": 5, "width": 10, "height": 5}
    assert_close(out["scale"], 8)
    assert out["normalized_path"] == "M10 20 L90 20 L90 60 Z"


def test_relative_commands_are_measured_absolute(tmp_path: Path) -> None:
    out = run_norm(tmp_path, {"path": "m5 5 l10 0 l0 10 z"})
    assert out["bounds"]["min_x"] == 5
    assert out["bounds"]["max_y"] == 15
    assert out["commands"] == 4


def test_horizontal_and_vertical_are_converted_to_lines(tmp_path: Path) -> None:
    out = run_norm(tmp_path, {"path": "M2 3 H12 V9 h-4 v-2", "precision": 2})
    assert out["bounds"] == {"min_x": 2, "min_y": 3, "max_x": 12, "max_y": 9, "width": 10, "height": 6}
    assert "H" not in out["normalized_path"]
    assert "V" not in out["normalized_path"]


def test_repeated_moveto_pairs_become_lines(tmp_path: Path) -> None:
    out = run_norm(tmp_path, {"path": "M0 0 10 0 10 10", "viewport": {"width": 10, "height": 10}})
    assert out["commands"] == 3
    assert out["normalized_path"].startswith("M0 0 L10 0 L10 10")


def test_comma_and_sign_separated_numbers(tmp_path: Path) -> None:
    out = run_norm(tmp_path, {"path": "M0-5L10.5.25", "precision": 3})
    assert out["bounds"]["min_y"] == -5
    assert out["bounds"]["max_x"] == 10.5


def test_quadratic_curve_interior_extremum(tmp_path: Path) -> None:
    out = run_norm(tmp_path, {"path": "M0 0 Q10 20 20 0", "precision": 3})
    assert_close(out["bounds"]["max_y"], 10)
    assert out["bounds"]["max_x"] == 20


def test_cubic_curve_interior_extremum(tmp_path: Path) -> None:
    out = run_norm(tmp_path, {"path": "M0 0 C0 30 30 30 30 0", "precision": 3})
    assert_close(out["bounds"]["max_y"], 22.5)
    assert out["bounds"]["min_x"] == 0


def test_multiple_subpaths_and_closepath(tmp_path: Path) -> None:
    out = run_norm(tmp_path, {"path": "M0 0 L2 0 M10 10 l0 5 z"})
    assert out["bounds"]["max_y"] == 15
    assert out["commands"] == 5


def test_degenerate_vertical_path_uses_nonzero_dimension_for_scale(tmp_path: Path) -> None:
    out = run_norm(tmp_path, {"path": "M5 0 L5 10", "viewport": {"width": 40, "height": 100}, "padding": 10})
    assert_close(out["scale"], 8)
    assert out["bounds"]["width"] == 0
    assert out["translate"]["x"] == -20
    assert out["normalized_path"].startswith("M20 10")


def test_precision_rounds_numeric_outputs_and_path(tmp_path: Path) -> None:
    out = run_norm(tmp_path, {"path": "M0 0 L3 2", "viewport": {"width": 10, "height": 10}, "precision": 1})
    assert out["scale"] == 3.3
    assert ".333" not in out["normalized_path"]


def test_unsupported_command_exits_two_without_output(tmp_path: Path) -> None:
    inp = tmp_path / "in.json"
    out = tmp_path / "out.json"
    inp.write_text(json.dumps({"path": "M0 0 A1 1 0 0 1 2 2"}), encoding="utf-8")
    proc = subprocess.run([sys.executable, "-m", "svgpathnorm.bounds", str(inp), str(out)], cwd=ROOT, env={**os.environ, "PYTHONPATH": str(ROOT)}, check=False)
    assert proc.returncode == 2
    assert not out.exists()
