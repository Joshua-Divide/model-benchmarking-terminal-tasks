# harbor-task telemetry-rollover-sessionizer
from __future__ import annotations

import importlib
import json
import os
import sys
from pathlib import Path

ROOT = Path(os.environ.get("TASK_ROOT", Path(__file__).resolve().parents[1]))
MODULE = "telemetryroll.sessionize"
CASES = [{'name': 'events_are_sorted_by_timestamp_then_id', 'payload': {'modulus': 16, 'events': [{'id': 'b', 'seq': 1, 'timestamp': 10, 'duration': 2}, {'id': 'a', 'seq': 0, 'timestamp': 10, 'duration': 1}], 'windows': [[0, 20]]}}, {'name': 'wraparound_extends_absolute_sequence', 'payload': {'modulus': 16, 'events': [{'id': 'x', 'seq': 14, 'timestamp': 1, 'duration': 1}, {'id': 'y', 'seq': 15, 'timestamp': 2, 'duration': 1}, {'id': 'z', 'seq': 0, 'timestamp': 3, 'duration': 1}], 'windows': []}}, {'name': 'small_sequence_drop_is_gap_not_wrap', 'payload': {'modulus': 16, 'events': [{'id': 'x', 'seq': 8, 'timestamp': 1, 'duration': 1}, {'id': 'y', 'seq': 6, 'timestamp': 2, 'duration': 1}], 'windows': []}}, {'name': 'reset_starts_new_discontinuity', 'payload': {'modulus': 16, 'events': [{'id': 'x', 'seq': 8, 'timestamp': 1, 'duration': 1}, {'id': 'r', 'seq': 2, 'timestamp': 2, 'duration': 1, 'reset': True}, {'id': 'y', 'seq': 3, 'timestamp': 3, 'duration': 1}], 'windows': []}}, {'name': 'timestamp_overlap_is_per_discontinuity', 'payload': {'modulus': 32, 'events': [{'id': 'a', 'seq': 1, 'timestamp': 0, 'duration': 10}, {'id': 'b', 'seq': 2, 'timestamp': 5, 'duration': 1}, {'id': 'c', 'seq': 0, 'timestamp': 6, 'duration': 1, 'reset': True}], 'windows': []}}, {'name': 'window_membership_uses_half_open_overlap', 'payload': {'modulus': 64, 'events': [{'id': 'a', 'seq': 1, 'timestamp': 10, 'duration': 5}, {'id': 'b', 'seq': 2, 'timestamp': 15, 'duration': 5}], 'windows': [[0, 10], [10, 15], [14, 16], [20, 30]]}}, {'name': 'sequence_gap_is_counted', 'payload': {'modulus': 64, 'events': [{'id': 'a', 'seq': 1, 'timestamp': 1, 'duration': 1}, {'id': 'b', 'seq': 3, 'timestamp': 2, 'duration': 1}], 'windows': []}}, {'name': 'multiple_windows_can_match_one_event', 'payload': {'modulus': 64, 'events': [{'id': 'telemetry_rollover_sessionizer-evt', 'seq': 1, 'timestamp': 100, 'duration': 50}], 'windows': [[90, 110], [120, 130], [150, 160]]}}, {'name': 'summary_counts_resets_gaps_and_overlaps_together', 'payload': {'modulus': 8, 'events': [{'id': 'a', 'seq': 6, 'timestamp': 0, 'duration': 4}, {'id': 'b', 'seq': 0, 'timestamp': 2, 'duration': 4}, {'id': 'c', 'seq': 5, 'timestamp': 10, 'duration': 1, 'reset': True}, {'id': 'd', 'seq': 7, 'timestamp': 11, 'duration': 1}], 'windows': [[0, 99]]}}]
CASE_MAP = {case["name"]: case["payload"] for case in CASES}
SUMMARY_KEYS = ['discontinuities', 'event_count', 'gaps', 'overlaps']


def solve_payload(payload: dict) -> dict:
    modulus = int(payload.get("modulus", 256))
    events = sorted(payload.get("events", []), key=lambda e: (int(e.get("timestamp", 0)), str(e.get("id", ""))))
    windows = payload.get("windows", [])
    errors = []
    items = []
    epoch = 0
    last_seq = None
    last_abs = None
    last_end_by_disc = {}
    discontinuity = 0
    gaps = 0
    overlaps = 0
    for pos, event in enumerate(events):
        seq = int(event.get("seq", 0))
        if event.get("reset"):
            discontinuity += 1
            epoch = 0
            last_seq = None
            last_abs = None
        elif last_seq is not None and seq < last_seq and (last_seq - seq) > modulus // 2:
            epoch += 1
        abs_seq = epoch * modulus + seq
        if last_abs is not None and abs_seq != last_abs + 1 and not event.get("reset"):
            gaps += 1
            errors.append({"code": "sequence_gap", "path": f"events[{pos}]", "detail": f"{last_abs}->{abs_seq}"})
        start = int(event.get("timestamp", 0))
        end = start + int(event.get("duration", 0))
        prev_end = last_end_by_disc.get(discontinuity)
        if prev_end is not None and start < prev_end:
            overlaps += 1
            errors.append({"code": "timestamp_overlap", "path": f"events[{pos}]", "detail": str(event.get("id", pos))})
        last_end_by_disc[discontinuity] = max(prev_end or end, end)
        member = []
        for wpos, window in enumerate(windows):
            wstart, wend = int(window[0]), int(window[1])
            if start < wend and end > wstart:
                member.append(wpos)
        items.append({"id": str(event.get("id", pos)), "absolute_seq": abs_seq, "discontinuity": discontinuity, "start": start, "end": end, "windows": member})
        last_seq = seq
        last_abs = abs_seq
    summary = {"event_count": len(items), "discontinuities": discontinuity, "gaps": gaps, "overlaps": overlaps}
    return {"valid": not errors, "summary": summary, "items": items, "errors": errors}


def _run_module(tmp_path: Path, payload: dict) -> dict:
    src = tmp_path / "input.json"
    dst = tmp_path / "output.json"
    src.write_text(json.dumps(payload), encoding="utf-8")
    sys.path.insert(0, str(ROOT))
    try:
        module = importlib.import_module(MODULE)
        rc = module.main([str(src), str(dst)])
    finally:
        try:
            sys.path.remove(str(ROOT))
        except ValueError:
            pass
    assert rc == 0
    assert dst.exists(), "CLI did not write the requested output file"
    return json.loads(dst.read_text(encoding="utf-8"))


def _check_case(tmp_path: Path, name: str) -> None:
    payload = CASE_MAP[name]
    expected = solve_payload(json.loads(json.dumps(payload)))
    actual = _run_module(tmp_path, payload)
    assert actual == expected


def test_cli_contract_writes_output_file_and_schema(tmp_path: Path) -> None:
    actual = _run_module(tmp_path, CASES[0]["payload"])
    assert set(actual) == {"valid", "summary", "items", "errors"}
    assert sorted(actual["summary"]) == SUMMARY_KEYS
    assert isinstance(actual["items"], list)
    assert isinstance(actual["errors"], list)
    for err in actual["errors"]:
        assert set(err) == {"code", "path", "detail"}


def test_wrong_argument_count_returns_2() -> None:
    sys.path.insert(0, str(ROOT))
    try:
        module = importlib.import_module(MODULE)
        assert module.main([]) == 2
    finally:
        try:
            sys.path.remove(str(ROOT))
        except ValueError:
            pass


def test_unparseable_input_returns_2_without_output(tmp_path: Path) -> None:
    bad = tmp_path / "bad.json"
    out = tmp_path / "out.json"
    bad.write_text("{not-json", encoding="utf-8")
    sys.path.insert(0, str(ROOT))
    try:
        module = importlib.import_module(MODULE)
        assert module.main([str(bad), str(out)]) == 2
    finally:
        try:
            sys.path.remove(str(ROOT))
        except ValueError:
            pass
    assert not out.exists()

def test_events_are_sorted_by_timestamp_then_id(tmp_path: Path) -> None:
    _check_case(tmp_path, 'events_are_sorted_by_timestamp_then_id')

def test_wraparound_extends_absolute_sequence(tmp_path: Path) -> None:
    _check_case(tmp_path, 'wraparound_extends_absolute_sequence')

def test_small_sequence_drop_is_gap_not_wrap(tmp_path: Path) -> None:
    _check_case(tmp_path, 'small_sequence_drop_is_gap_not_wrap')

def test_reset_starts_new_discontinuity(tmp_path: Path) -> None:
    _check_case(tmp_path, 'reset_starts_new_discontinuity')

def test_timestamp_overlap_is_per_discontinuity(tmp_path: Path) -> None:
    _check_case(tmp_path, 'timestamp_overlap_is_per_discontinuity')

def test_window_membership_uses_half_open_overlap(tmp_path: Path) -> None:
    _check_case(tmp_path, 'window_membership_uses_half_open_overlap')

def test_sequence_gap_is_counted(tmp_path: Path) -> None:
    _check_case(tmp_path, 'sequence_gap_is_counted')

def test_multiple_windows_can_match_one_event(tmp_path: Path) -> None:
    _check_case(tmp_path, 'multiple_windows_can_match_one_event')

def test_summary_counts_resets_gaps_and_overlaps_together(tmp_path: Path) -> None:
    _check_case(tmp_path, 'summary_counts_resets_gaps_and_overlaps_together')

