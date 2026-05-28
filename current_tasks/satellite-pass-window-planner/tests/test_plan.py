# harbor-task satellite-pass-window-planner
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(os.environ.get("TASK_ROOT", Path(__file__).resolve().parents[1]))


def sample(site: str, sat: str, minute: int, elevation: float, azimuth: float = 100) -> dict:
    return {"site": site, "satellite": sat, "t": f"2026-05-21T00:{minute:02d}:00Z", "elevation": elevation, "azimuth": azimuth}


def run_plan(tmp_path: Path, payload: dict) -> dict:
    inp = tmp_path / "in.json"
    out = tmp_path / "out.json"
    inp.write_text(json.dumps(payload), encoding="utf-8")
    proc = subprocess.run([sys.executable, "-m", "satpass.plan", str(inp), str(out)], cwd=ROOT, env={**os.environ, "PYTHONPATH": str(ROOT)}, text=True, capture_output=True, check=False)
    assert proc.returncode == 0, proc.stderr
    return json.loads(out.read_text(encoding="utf-8"))


def base(samples: list[dict], **extra: object) -> dict:
    data = {"sites": [{"id": "A", "min_elevation": 10}, {"id": "B", "min_elevation": 20}], "satellites": [{"id": "S1", "priority": 3}, {"id": "S2", "priority": 9}], "samples": samples}
    data.update(extra)
    return data


def test_interpolates_rise_and_set_crossings(tmp_path: Path) -> None:
    out = run_plan(tmp_path, base([sample("A", "S1", 0, 0), sample("A", "S1", 2, 20), sample("A", "S1", 4, 0)]))
    [p] = out["passes"]
    assert p["start"] == "2026-05-21T00:01:00Z"
    assert p["end"] == "2026-05-21T00:03:00Z"
    assert p["duration_sec"] == 120


def test_sample_exactly_on_threshold_counts_visible(tmp_path: Path) -> None:
    out = run_plan(tmp_path, base([sample("A", "S1", 0, 10), sample("A", "S1", 1, 15), sample("A", "S1", 2, 10)]))
    assert out["passes"][0]["start"] == "2026-05-21T00:00:00Z"
    assert out["passes"][0]["end"] == "2026-05-21T00:02:00Z"


def test_below_threshold_series_produces_no_pass(tmp_path: Path) -> None:
    out = run_plan(tmp_path, base([sample("A", "S1", 0, 0), sample("A", "S1", 1, 5)]))
    assert out["passes"] == []
    assert out["summary"]["pass_count"] == 0


def test_site_specific_threshold_is_used(tmp_path: Path) -> None:
    out = run_plan(tmp_path, base([sample("B", "S1", 0, 10), sample("B", "S1", 1, 30), sample("B", "S1", 2, 10)]))
    assert out["passes"][0]["start"] == "2026-05-21T00:00:30Z"
    assert out["passes"][0]["end"] == "2026-05-21T00:01:30Z"


def test_windows_merge_when_gap_is_small_enough(tmp_path: Path) -> None:
    samples = [sample("A", "S1", 0, 15), sample("A", "S1", 1, 15), sample("A", "S1", 2, 5), sample("A", "S1", 3, 15), sample("A", "S1", 4, 15)]
    out = run_plan(tmp_path, base(samples, merge_gap_sec=120))
    assert len(out["passes"]) == 1
    assert out["passes"][0]["duration_sec"] == 240


def test_short_windows_are_filtered_after_merge(tmp_path: Path) -> None:
    samples = [sample("A", "S1", 0, 0), sample("A", "S1", 1, 20), sample("A", "S1", 2, 0)]
    out = run_plan(tmp_path, base(samples, min_duration_sec=180))
    assert out["passes"] == []


def test_peak_metadata_uses_highest_earliest_sample(tmp_path: Path) -> None:
    samples = [sample("A", "S1", 0, 0), sample("A", "S1", 1, 20, 111), sample("A", "S1", 2, 20, 222), sample("A", "S1", 3, 0)]
    out = run_plan(tmp_path, base(samples))
    assert out["passes"][0]["peak_time"] == "2026-05-21T00:01:00Z"
    assert out["passes"][0]["peak_elevation"] == 20
    assert out["passes"][0]["azimuth_at_peak"] == 111


def test_conflicts_are_reported_for_same_site_overlap(tmp_path: Path) -> None:
    samples = [sample("A", "S1", 0, 20), sample("A", "S1", 4, 20), sample("A", "S2", 2, 25), sample("A", "S2", 5, 25)]
    out = run_plan(tmp_path, base(samples))
    assert out["conflicts"][0]["overlap_sec"] == 120
    assert out["conflicts"][0]["site"] == "A"


def test_no_conflict_across_different_sites(tmp_path: Path) -> None:
    samples = [sample("A", "S1", 0, 20), sample("A", "S1", 4, 20), sample("B", "S2", 1, 25), sample("B", "S2", 3, 25)]
    out = run_plan(tmp_path, base(samples))
    assert out["summary"]["conflict_count"] == 0


def test_pass_sorting_uses_start_site_priority_satellite(tmp_path: Path) -> None:
    samples = [sample("A", "S1", 0, 20), sample("A", "S1", 1, 20), sample("A", "S2", 0, 25), sample("A", "S2", 1, 25)]
    out = run_plan(tmp_path, base(samples))
    assert [p["satellite"] for p in out["passes"]] == ["S2", "S1"]


def test_bad_timestamp_exits_two_without_output(tmp_path: Path) -> None:
    inp = tmp_path / "in.json"
    out = tmp_path / "out.json"
    inp.write_text(json.dumps(base([{"site": "A", "satellite": "S1", "t": "not-time", "elevation": 1, "azimuth": 1}])), encoding="utf-8")
    proc = subprocess.run([sys.executable, "-m", "satpass.plan", str(inp), str(out)], cwd=ROOT, env={**os.environ, "PYTHONPATH": str(ROOT)}, check=False)
    assert proc.returncode == 2
    assert not out.exists()
