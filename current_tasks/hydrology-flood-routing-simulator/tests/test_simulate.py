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
        [sys.executable, "-m", "floodroute.simulate", str(input_path), str(output_path)],
        cwd=TASK_ROOT,
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    return json.loads(output_path.read_text(encoding="utf-8"))


def reach(reach_id: str = "r1", upstream: str = "A", downstream: str = "B") -> dict:
    return {"id": reach_id, "from": upstream, "to": downstream, "K_hours": 1.0, "X": 0.2}


def base_payload() -> dict:
    return {"dt_hours": 1.0, "timesteps": 4, "nodes": ["A", "B"], "inflows": {"A": [0.0, 10.0, 10.0, 0.0]}, "reaches": [reach()]}


def test_muskingum_coefficients_are_reported(tmp_path: Path) -> None:
    out = run_cli(tmp_path, base_payload())
    assert out["coefficients"]["r1"] == {"C0": 0.230769, "C1": 0.538462, "C2": 0.230769}


def test_single_reach_routes_and_attenuates_hydrograph(tmp_path: Path) -> None:
    out = run_cli(tmp_path, base_payload())
    assert out["reach_flows"]["r1"] == [0.0, 2.307692, 8.224852, 7.282658]
    assert out["hydrographs"]["B"] == [0.0, 2.307692, 8.224852, 7.282658]
    assert out["terminal_nodes"] == ["B"]


def test_confluence_sums_routed_upstream_contributions(tmp_path: Path) -> None:
    payload = {
        "dt_hours": 1.0,
        "timesteps": 2,
        "nodes": ["A", "B", "C"],
        "inflows": {"A": [0.0, 10.0], "B": [0.0, 5.0]},
        "reaches": [reach("ra", "A", "C"), reach("rb", "B", "C")],
    }
    out = run_cli(tmp_path, payload)
    assert out["hydrographs"]["C"] == [0.0, 3.461538]


def test_chained_reaches_use_same_timestep_upstream_output(tmp_path: Path) -> None:
    payload = {
        "dt_hours": 1.0,
        "timesteps": 2,
        "nodes": ["A", "B", "C"],
        "inflows": {"A": [0.0, 10.0]},
        "reaches": [reach("r1", "A", "B"), reach("r2", "B", "C")],
    }
    out = run_cli(tmp_path, payload)
    assert out["reach_flows"]["r1"] == [0.0, 2.307692]
    assert out["reach_flows"]["r2"] == [0.0, 0.532544]
    assert out["hydrographs"]["C"] == [0.0, 0.532544]


def test_initial_outflow_overrides_timestep_zero(tmp_path: Path) -> None:
    payload = {"dt_hours": 1.0, "timesteps": 2, "nodes": ["A", "B"], "inflows": {"A": [5.0, 5.0]}, "reaches": [reach() | {"initial_outflow": 2.0}]}
    out = run_cli(tmp_path, payload)
    assert out["reach_flows"]["r1"] == [2.0, 4.307692]
    assert out["hydrographs"]["B"] == [2.0, 4.307692]


def test_missing_inflow_nodes_default_to_zero(tmp_path: Path) -> None:
    payload = {"dt_hours": 1.0, "timesteps": 3, "nodes": ["A", "B"], "reaches": [reach()]}
    out = run_cli(tmp_path, payload)
    assert out["hydrographs"] == {"A": [0.0, 0.0, 0.0], "B": [0.0, 0.0, 0.0]}


def test_peaks_include_nodes_then_reaches_with_earliest_tie(tmp_path: Path) -> None:
    payload = base_payload()
    payload["inflows"]["A"] = [0.0, 10.0, 10.0, 0.0]
    out = run_cli(tmp_path, payload)
    assert out["peaks"][0] == {"id": "node:A", "time_index": 1, "flow": 10.0}
    assert out["peaks"][-1] == {"id": "reach:r1", "time_index": 2, "flow": 8.224852}


def test_unknown_inflow_node_is_error(tmp_path: Path) -> None:
    payload = base_payload()
    payload["inflows"]["Z"] = [0.0, 0.0, 0.0, 0.0]
    out = run_cli(tmp_path, payload)
    assert out["ok"] is False
    assert out["errors"][0]["code"] == "unknown_node"


def test_bad_hydrograph_length_is_error(tmp_path: Path) -> None:
    payload = base_payload()
    payload["inflows"]["A"] = [1.0, 2.0]
    out = run_cli(tmp_path, payload)
    assert out["ok"] is False
    assert out["errors"][0]["code"] == "bad_hydrograph_length"


def test_unstable_reach_is_error(tmp_path: Path) -> None:
    payload = base_payload()
    payload["reaches"][0]["K_hours"] = 10.0
    out = run_cli(tmp_path, payload)
    assert out["ok"] is False
    assert out["errors"][0]["code"] == "unstable_reach"


def test_cycle_is_detected(tmp_path: Path) -> None:
    payload = {"dt_hours": 1.0, "timesteps": 2, "nodes": ["A", "B"], "inflows": {"A": [1.0, 1.0]}, "reaches": [reach("ab", "A", "B"), reach("ba", "B", "A")]}
    out = run_cli(tmp_path, payload)
    assert out["ok"] is False
    assert out["errors"][0]["code"] == "cycle_detected"
