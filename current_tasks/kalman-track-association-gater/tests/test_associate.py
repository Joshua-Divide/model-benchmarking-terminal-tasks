from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest


TASK_ROOT = Path(os.environ.get("TASK_ROOT", Path(__file__).resolve().parents[1]))


def run_cli(tmp_path: Path, payload: dict) -> dict:
    input_path = tmp_path / "input.json"
    output_path = tmp_path / "output.json"
    input_path.write_text(json.dumps(payload), encoding="utf-8")
    env = os.environ.copy()
    env["PYTHONPATH"] = str(TASK_ROOT)
    completed = subprocess.run(
        [sys.executable, "-m", "kalmangate.associate", str(input_path), str(output_path)],
        cwd=TASK_ROOT,
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    assert output_path.exists(), completed.stderr
    return json.loads(output_path.read_text(encoding="utf-8"))


def base_payload() -> dict:
    return {
        "time": 2.0,
        "gating": {"mahalanobis2": 9.0, "process_variance": 0.0},
        "tracks": [
            {
                "id": "T1",
                "t": 0.0,
                "state": [0.0, 0.0, 2.0, -1.0],
                "covariance": [
                    [1.0, 0.0, 0.0, 0.0],
                    [0.0, 1.0, 0.0, 0.0],
                    [0.0, 0.0, 0.25, 0.0],
                    [0.0, 0.0, 0.0, 0.25],
                ],
            }
        ],
        "detections": [{"id": "D1", "z": [4.5, -1.5], "covariance": [[0.5, 0.0], [0.0, 0.5]]}],
    }


def test_predicts_constant_velocity_and_reports_residual(tmp_path: Path) -> None:
    out = run_cli(tmp_path, base_payload())
    assert out["ok"] is True
    assert out["assignments"][0]["track_id"] == "T1"
    assert out["assignments"][0]["detection_id"] == "D1"
    assert out["assignments"][0]["predicted"] == [4.0, -2.0]
    assert out["assignments"][0]["residual"] == [0.5, 0.5]
    assert out["assignments"][0]["mahalanobis2"] == pytest.approx(0.2, abs=1e-6)


def test_rejects_candidate_by_mahalanobis_gate(tmp_path: Path) -> None:
    payload = base_payload()
    payload["gating"]["mahalanobis2"] = 0.1
    out = run_cli(tmp_path, payload)
    assert out["assignments"] == []
    assert out["unassigned_tracks"] == ["T1"]
    assert out["unassigned_detections"] == ["D1"]
    assert out["candidates"][0]["accepted"] is False
    assert out["candidates"][0]["reason"] == "mahalanobis"


def test_axis_residual_gate_takes_precedence(tmp_path: Path) -> None:
    payload = base_payload()
    payload["gating"]["max_abs_residual"] = [0.25, 10.0]
    out = run_cli(tmp_path, payload)
    assert out["assignments"] == []
    assert out["candidates"][0]["reason"] == "position_delta"


def test_detection_covariance_off_diagonal_changes_distance(tmp_path: Path) -> None:
    payload = {
        "time": 0.0,
        "gating": {"mahalanobis2": 10.0},
        "tracks": [
            {
                "id": "T",
                "t": 0.0,
                "state": [0.0, 0.0, 0.0, 0.0],
                "covariance": [[1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0], [0.0, 0.0, 1.0, 0.0], [0.0, 0.0, 0.0, 1.0]],
            }
        ],
        "detections": [{"id": "D", "z": [1.0, 1.0], "covariance": [[1.0, 0.5], [0.5, 1.0]]}],
    }
    out = run_cli(tmp_path, payload)
    assert out["assignments"][0]["mahalanobis2"] == pytest.approx(0.8, abs=1e-6)


def test_process_noise_expands_gate_covariance(tmp_path: Path) -> None:
    payload = base_payload()
    payload["gating"]["process_variance"] = 2.0
    out = run_cli(tmp_path, payload)
    assert out["assignments"][0]["mahalanobis2"] == pytest.approx(0.047619, abs=1e-6)


def test_global_assignment_is_not_greedy(tmp_path: Path) -> None:
    payload = {
        "time": 0.0,
        "gating": {"mahalanobis2": 100.0},
        "tracks": [
            {"id": "A", "t": 0.0, "state": [0.0, 0.0, 0.0, 0.0], "covariance": [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]]},
            {"id": "B", "t": 0.0, "state": [2.0, 0.0, 0.0, 0.0], "covariance": [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]]},
        ],
        "detections": [
            {"id": "d1", "z": [1.0, 0.0], "covariance": [[0.0, 0.0], [0.0, 0.0]]},
            {"id": "d2", "z": [3.0, 0.0], "covariance": [[0.0, 0.0], [0.0, 0.0]]},
        ],
    }
    out = run_cli(tmp_path, payload)
    assert [(a["track_id"], a["detection_id"]) for a in out["assignments"]] == [("A", "d1"), ("B", "d2")]


def test_assignment_tie_breaks_by_pair_ids(tmp_path: Path) -> None:
    payload = {
        "time": 0.0,
        "gating": {"mahalanobis2": 10.0},
        "tracks": [
            {"id": "A", "t": 0.0, "state": [0.0, 0.0, 0.0, 0.0], "covariance": [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]]}
        ],
        "detections": [
            {"id": "d1", "z": [1.0, 0.0], "covariance": [[0.0, 0.0], [0.0, 0.0]]},
            {"id": "d2", "z": [-1.0, 0.0], "covariance": [[0.0, 0.0], [0.0, 0.0]]},
        ],
    }
    out = run_cli(tmp_path, payload)
    assert out["assignments"][0]["detection_id"] == "d1"
    assert out["unassigned_detections"] == ["d2"]


def test_duplicate_track_ids_return_structured_error(tmp_path: Path) -> None:
    payload = base_payload()
    payload["tracks"].append(dict(payload["tracks"][0]))
    out = run_cli(tmp_path, payload)
    assert out["ok"] is False
    assert [error["code"] for error in out["errors"]] == ["duplicate_track"]
    assert out["assignments"] == []


def test_singular_innovation_is_reported(tmp_path: Path) -> None:
    payload = {
        "time": 0.0,
        "gating": {"mahalanobis2": 10.0},
        "tracks": [{"id": "T", "t": 0.0, "state": [0, 0, 0, 0], "covariance": [[0, 0, 0, 0], [0, 0, 0, 0], [0, 0, 0, 0], [0, 0, 0, 0]]}],
        "detections": [{"id": "D", "z": [0, 0], "covariance": [[0, 0], [0, 0]]}],
    }
    out = run_cli(tmp_path, payload)
    assert out["ok"] is False
    assert out["errors"][0]["code"] == "singular_innovation"


def test_candidate_and_unassigned_order_follow_input_order(tmp_path: Path) -> None:
    payload = base_payload()
    payload["tracks"].append(
        {
            "id": "T2",
            "t": 2.0,
            "state": [100.0, 100.0, 0.0, 0.0],
            "covariance": [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]],
        }
    )
    payload["detections"].append({"id": "D2", "z": [101.0, 100.0], "covariance": [[1, 0], [0, 1]]})
    out = run_cli(tmp_path, payload)
    assert [(c["track_id"], c["detection_id"]) for c in out["candidates"]] == [
        ("T1", "D1"),
        ("T1", "D2"),
        ("T2", "D1"),
        ("T2", "D2"),
    ]
    assert out["unassigned_tracks"] == []
    assert out["unassigned_detections"] == []
