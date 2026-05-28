from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

TASK_ROOT = Path(os.environ.get("TASK_ROOT", Path(__file__).resolve().parents[1]))


def run_cli(tmp_path: Path, payload: dict) -> dict:
    input_path = tmp_path / "input.json"
    output_path = tmp_path / "output.json"
    input_path.write_text(json.dumps(payload), encoding="utf-8")
    env = os.environ.copy()
    env["PYTHONPATH"] = str(TASK_ROOT)
    completed = subprocess.run(
        [sys.executable, "-m", "femboundary.apply", str(input_path), str(output_path)],
        cwd=TASK_ROOT,
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    return json.loads(output_path.read_text(encoding="utf-8"))


def base_model() -> dict:
    return {
        "nodes": ["n1", "n2"],
        "components": ["ux", "uy"],
        "node_sets": {"left": ["n1"], "right": ["n2"]},
        "stiffness": [
            [10.0, 2.0, -3.0, 0.0],
            [2.0, 8.0, 0.0, -1.0],
            [-3.0, 0.0, 6.0, 1.0],
            [0.0, -1.0, 1.0, 5.0],
        ],
        "loads": [{"target": {"node": "n2", "component": "ux"}, "value": 4.0}],
        "dirichlet": [{"target": {"node": "n1", "component": "ux"}, "value": 0.5}],
    }


def test_nonzero_dirichlet_adjusts_rhs_from_original_stiffness(tmp_path: Path) -> None:
    out = run_cli(tmp_path, base_model())
    assert out["ok"] is True
    assert out["dofs"] == ["n1.ux", "n1.uy", "n2.ux", "n2.uy"]
    assert out["modified_load"] == [0.5, -1.0, 5.5, 0.0]
    assert out["modified_stiffness"][0] == [1.0, 0.0, 0.0, 0.0]
    assert [row[0] for row in out["modified_stiffness"]] == [1.0, 0.0, 0.0, 0.0]


def test_set_targets_expand_in_node_and_component_order(tmp_path: Path) -> None:
    payload = base_model()
    payload["dirichlet"] = [{"target": {"set": "right", "components": ["uy", "ux"]}, "value": -2.0}]
    out = run_cli(tmp_path, payload)
    assert out["prescribed"] == [{"dof": "n2.ux", "value": -2.0}, {"dof": "n2.uy", "value": -2.0}]
    assert out["modified_load"][2:] == [-2.0, -2.0]


def test_loads_accumulate_across_direct_dof_node_and_set_targets(tmp_path: Path) -> None:
    payload = base_model()
    payload["loads"] = [
        {"target": {"dof": "n2.ux"}, "value": 1.0},
        {"target": {"node": "n2", "component": "ux"}, "value": 2.5},
        {"target": {"set": "right", "components": ["ux", "uy"]}, "value": -1.0},
    ]
    payload["dirichlet"] = []
    out = run_cli(tmp_path, payload)
    assert out["modified_load"] == [0.0, 0.0, 2.5, -1.0]
    assert out["applied_loads"] == [{"dof": "n2.ux", "value": 2.5}, {"dof": "n2.uy", "value": -1.0}]


def test_duplicate_same_dirichlet_value_collapses(tmp_path: Path) -> None:
    payload = base_model()
    payload["dirichlet"].append({"target": {"dof": "n1.ux"}, "value": 0.5})
    out = run_cli(tmp_path, payload)
    assert out["ok"] is True
    assert out["prescribed"] == [{"dof": "n1.ux", "value": 0.5}]


def test_conflicting_dirichlet_values_are_errors(tmp_path: Path) -> None:
    payload = base_model()
    payload["dirichlet"].append({"target": {"dof": "n1.ux"}, "value": 0.25})
    out = run_cli(tmp_path, payload)
    assert out["ok"] is False
    assert out["errors"][0]["code"] == "conflicting_dirichlet"
    assert out["modified_stiffness"] == []


def test_unknown_node_set_is_reported(tmp_path: Path) -> None:
    payload = base_model()
    payload["loads"] = [{"target": {"set": "missing", "components": ["ux"]}, "value": 1.0}]
    out = run_cli(tmp_path, payload)
    assert out["ok"] is False
    assert out["errors"][0]["code"] == "unknown_set"


def test_unknown_component_is_reported(tmp_path: Path) -> None:
    payload = base_model()
    payload["dirichlet"] = [{"target": {"node": "n1", "component": "rz"}, "value": 0.0}]
    out = run_cli(tmp_path, payload)
    assert out["ok"] is False
    assert out["errors"][0]["code"] == "unknown_component"


def test_bad_stiffness_shape_is_reported(tmp_path: Path) -> None:
    payload = base_model()
    payload["stiffness"] = [[1.0, 2.0], [3.0, 4.0]]
    out = run_cli(tmp_path, payload)
    assert out["ok"] is False
    assert out["errors"][0]["code"] == "bad_stiffness_shape"


def test_all_dofs_can_be_prescribed_without_incremental_rhs_leakage(tmp_path: Path) -> None:
    payload = base_model()
    payload["dirichlet"] = [{"target": {"set": "left", "components": ["ux", "uy"]}, "value": 1.0}, {"target": {"set": "right", "components": ["ux", "uy"]}, "value": -1.0}]
    out = run_cli(tmp_path, payload)
    assert out["modified_stiffness"] == [[1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0], [0.0, 0.0, 1.0, 0.0], [0.0, 0.0, 0.0, 1.0]]
    assert out["modified_load"] == [1.0, 1.0, -1.0, -1.0]


def test_modified_matrix_remains_symmetric_with_multiple_constraints(tmp_path: Path) -> None:
    payload = base_model()
    payload["dirichlet"] = [{"target": {"dof": "n1.uy"}, "value": 0.25}, {"target": {"dof": "n2.uy"}, "value": -0.5}]
    out = run_cli(tmp_path, payload)
    matrix = out["modified_stiffness"]
    assert matrix == [list(row) for row in zip(*matrix)]
    assert out["modified_load"] == [-0.5, 0.25, 4.5, -0.5]
