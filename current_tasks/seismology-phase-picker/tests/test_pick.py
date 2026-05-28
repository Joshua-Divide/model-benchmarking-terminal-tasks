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
        [sys.executable, "-m", "phasepicker.pick", str(input_path), str(output_path)],
        cwd=TASK_ROOT,
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    return json.loads(output_path.read_text(encoding="utf-8"))


def station(station_id: str = "STA", z_pulse: float = 10.0, p_sample: int = 15, s_sample: int = 22) -> dict:
    z = [1.0] * 30
    n = [1.0] * 30
    e = [0.0] * 30
    z[p_sample] = z_pulse
    n[s_sample] = 9.0
    return {"id": station_id, "start_time": 100.0, "channels": {"Z": z, "N": n, "E": e}}


def base_payload() -> dict:
    return {
        "sampling_hz": 10.0,
        "config": {"sta_seconds": 0.2, "lta_seconds": 1.0, "trigger_on": 4.0, "trigger_off": 1.5, "s_min_after_p_seconds": 0.5},
        "stations": [station()],
    }


def test_detects_p_and_s_with_times_and_snr(tmp_path: Path) -> None:
    out = run_cli(tmp_path, base_payload())
    assert out["ok"] is True
    assert [(pick["phase"], pick["sample"], pick["time"]) for pick in out["picks"]] == [("P", 15, 101.5), ("S", 22, 102.2)]
    assert out["picks"][0]["snr"] == 5.5
    assert out["picks"][1]["snr"] == 5.0
    assert out["station_metrics"] == [{"station": "STA", "p_found": True, "s_found": True, "max_vertical_ratio": 5.5, "max_horizontal_ratio": 5.0}]


def test_p_polarity_down_from_vertical_sample_sign(tmp_path: Path) -> None:
    payload = base_payload()
    payload["stations"] = [station(z_pulse=-10.0)]
    out = run_cli(tmp_path, payload)
    assert out["picks"][0]["phase"] == "P"
    assert out["picks"][0]["polarity"] == "down"


def test_s_pick_waits_until_configured_delay_after_p(tmp_path: Path) -> None:
    payload = base_payload()
    st = station()
    st["channels"]["N"][17] = 20.0
    st["channels"]["N"][24] = 40.0
    st["channels"]["N"][22] = 1.0
    payload["stations"] = [st]
    out = run_cli(tmp_path, payload)
    assert [pick["sample"] for pick in out["picks"] if pick["phase"] == "S"] == [24]


def test_horizontal_trigger_without_p_does_not_emit_s(tmp_path: Path) -> None:
    payload = base_payload()
    st = station()
    st["channels"]["Z"] = [1.0] * 30
    payload["stations"] = [st]
    out = run_cli(tmp_path, payload)
    assert out["picks"] == []
    assert out["station_metrics"][0]["p_found"] is False
    assert out["station_metrics"][0]["s_found"] is False


def test_zero_lta_with_positive_sta_uses_large_finite_ratio(tmp_path: Path) -> None:
    payload = base_payload()
    z = [0.0] * 20
    n = [0.0] * 20
    e = [0.0] * 20
    z[10] = 3.0
    payload["stations"] = [{"id": "ZERO", "channels": {"Z": z, "N": n, "E": e}}]
    out = run_cli(tmp_path, payload)
    assert out["picks"][0]["station"] == "ZERO"
    assert out["picks"][0]["snr"] == 1000000000000.0


def test_multiple_stations_preserve_input_order_and_phase_order(tmp_path: Path) -> None:
    payload = base_payload()
    payload["stations"] = [station("B"), station("A")]
    out = run_cli(tmp_path, payload)
    assert [(pick["station"], pick["phase"]) for pick in out["picks"]] == [("B", "P"), ("B", "S"), ("A", "P"), ("A", "S")]


def test_duplicate_station_id_is_structured_error(tmp_path: Path) -> None:
    payload = base_payload()
    payload["stations"] = [station("DUP"), station("DUP")]
    out = run_cli(tmp_path, payload)
    assert out["ok"] is False
    assert out["errors"][0]["code"] == "duplicate_station"


def test_bad_config_when_lta_not_larger_than_sta(tmp_path: Path) -> None:
    payload = base_payload()
    payload["config"]["lta_seconds"] = 0.1
    out = run_cli(tmp_path, payload)
    assert out["ok"] is False
    assert out["errors"][0]["code"] == "bad_config"


def test_inconsistent_channel_lengths_are_errors(tmp_path: Path) -> None:
    payload = base_payload()
    payload["stations"][0]["channels"]["E"] = [0.0] * 29
    out = run_cli(tmp_path, payload)
    assert out["ok"] is False
    assert out["errors"][0]["code"] == "bad_channels"


def test_bad_sampling_rate_is_error(tmp_path: Path) -> None:
    payload = base_payload()
    payload["sampling_hz"] = 0.0
    out = run_cli(tmp_path, payload)
    assert out["ok"] is False
    assert out["errors"][0]["code"] == "bad_sampling_rate"
