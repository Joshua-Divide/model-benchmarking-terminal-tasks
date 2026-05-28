from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(os.environ.get("TASK_ROOT", Path(__file__).resolve().parents[1]))


def run_quant(tmp_path: Path, payload: dict) -> dict:
    src = tmp_path / "in.json"
    dst = tmp_path / "out.json"
    src.write_text(json.dumps(payload), encoding="utf-8")
    sys.path.insert(0, str(ROOT))
    try:
        from midiq import quantize
        rc = quantize.main([str(src), str(dst)])
    finally:
        try:
            sys.path.remove(str(ROOT))
        except ValueError:
            pass
    assert rc == 0
    return json.loads(dst.read_text(encoding="utf-8"))


def base(**overrides):
    payload = {"ppq": 480, "tempo_grid": 120, "note_grid": 60, "tempos": [], "notes": []}
    payload.update(overrides)
    return payload


def test_output_shape(tmp_path: Path) -> None:
    out = run_quant(tmp_path, base())
    assert set(out) == {"tempo_map", "notes", "errors", "valid"}


def test_default_tempo_inserted_at_zero(tmp_path: Path) -> None:
    out = run_quant(tmp_path, base(default_us_per_quarter=400000))
    assert out["tempo_map"] == [{"tick": 0, "us_per_quarter": 400000, "bpm": 150.0}]


def test_tempo_tick_rounds_to_nearest_grid_with_tie_up(tmp_path: Path) -> None:
    out = run_quant(tmp_path, base(tempos=[{"id": "t", "tick": 60, "us_per_quarter": 600000}]))
    assert [t["tick"] for t in out["tempo_map"]] == [0, 120]


def test_duplicate_quantized_tempo_keeps_last_input(tmp_path: Path) -> None:
    tempos = [{"id": "a", "tick": 119, "us_per_quarter": 600000}, {"id": "b", "tick": 121, "us_per_quarter": 300000}]
    out = run_quant(tmp_path, base(tempos=tempos))
    assert out["tempo_map"][1]["tick"] == 120
    assert out["tempo_map"][1]["us_per_quarter"] == 300000
    assert out["tempo_map"][1]["bpm"] == 200.0


def test_tempo_map_sorted_after_quantization(tmp_path: Path) -> None:
    tempos = [{"id": "late", "tick": 480, "us_per_quarter": 400000}, {"id": "early", "tick": 121, "us_per_quarter": 600000}]
    out = run_quant(tmp_path, base(tempos=tempos))
    assert [t["tick"] for t in out["tempo_map"]] == [0, 120, 480]


def test_note_start_and_end_are_quantized_independently(tmp_path: Path) -> None:
    note = {"id": "n", "tick": 61, "duration": 121, "pitch": 64}
    out = run_quant(tmp_path, base(notes=[note]))
    assert out["notes"][0]["tick"] == 60
    assert out["notes"][0]["duration"] == 120
    assert out["notes"][0]["drift_ticks"] == -1


def test_note_seconds_under_default_tempo(tmp_path: Path) -> None:
    note = {"id": "n", "tick": 0, "duration": 480, "pitch": 60}
    out = run_quant(tmp_path, base(notes=[note]))
    assert out["notes"][0]["start_seconds"] == 0.0
    assert out["notes"][0]["end_seconds"] == 0.5


def test_note_seconds_integrate_across_tempo_change(tmp_path: Path) -> None:
    tempos = [{"id": "slow", "tick": 480, "us_per_quarter": 1000000}]
    note = {"id": "n", "tick": 240, "duration": 480, "pitch": 60}
    out = run_quant(tmp_path, base(tempos=tempos, notes=[note]))
    assert out["notes"][0]["start_seconds"] == 0.25
    assert out["notes"][0]["end_seconds"] == 1.0


def test_notes_sorted_by_quantized_tick_then_original_order(tmp_path: Path) -> None:
    notes = [{"id": "b", "tick": 121, "duration": 60, "pitch": 61}, {"id": "a", "tick": 59, "duration": 60, "pitch": 60}]
    out = run_quant(tmp_path, base(notes=notes))
    assert [n["id"] for n in out["notes"]] == ["a", "b"]


def test_invalid_tempo_and_note_emit_errors(tmp_path: Path) -> None:
    out = run_quant(tmp_path, base(tempos=[{"id": "t", "tick": -1, "us_per_quarter": 0}], notes=[{"id": "n", "tick": 0, "duration": -1, "pitch": 60}]))
    assert not out["valid"]
    assert {e["kind"] for e in out["errors"]} == {"invalid_tempo", "invalid_note"}


def test_non_default_ppq_and_grid(tmp_path: Path) -> None:
    note = {"id": "n", "tick": 50, "duration": 100, "pitch": 70}
    out = run_quant(tmp_path, {"ppq": 100, "tempo_grid": 25, "note_grid": 25, "tempos": [], "notes": [note]})
    assert out["notes"][0]["tick"] == 50
    assert out["notes"][0]["end_seconds"] == 0.75
