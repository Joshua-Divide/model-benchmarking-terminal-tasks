# harbor-task airspace-conflict-separation-auditor
from __future__ import annotations

import importlib
import json
import os
import sys
from pathlib import Path

ROOT = Path(os.environ.get("TASK_ROOT", Path(__file__).resolve().parents[1]))
MODULE = "airspaceaudit.audit"
CASES = [{'name': 'highest_priority_rule_wins_overlap', 'payload': {'limits': [0, 100], 'rules': [{'id': 'base', 'range': [0, 100], 'priority': 1, 'action': 'allow'}, {'id': 'airspace_conflict_separation_auditor-deny', 'range': [20, 40], 'priority': 5, 'action': 'deny'}]}}, {'name': 'earlier_rule_wins_priority_tie', 'payload': {'limits': [0, 10], 'rules': [{'id': 'first', 'range': [0, 10], 'priority': 2, 'action': 'hold'}, {'id': 'second', 'range': [0, 10], 'priority': 2, 'action': 'release'}]}}, {'name': 'gaps_are_emitted', 'payload': {'limits': [0, 20], 'rules': [{'id': 'middle', 'range': [5, 15], 'priority': 1, 'action': 'cover'}]}}, {'name': 'adjacent_segments_merge_for_same_winner', 'payload': {'limits': [0, 30], 'rules': [{'id': 'r1', 'range': [0, 10], 'priority': 1, 'action': 'a'}, {'id': 'r1', 'range': [10, 30], 'priority': 1, 'action': 'a'}]}}, {'name': 'shadowed_rule_is_reported', 'payload': {'limits': [0, 50], 'rules': [{'id': 'strong', 'range': [0, 50], 'priority': 9, 'action': 'x'}, {'id': 'weak', 'range': [10, 20], 'priority': 1, 'action': 'y'}]}}, {'name': 'bad_range_outside_limits_is_reported', 'payload': {'limits': [10, 20], 'rules': [{'id': 'bad', 'range': [0, 12], 'priority': 1, 'action': 'x'}]}}, {'name': 'bad_empty_range_is_reported', 'payload': {'limits': [0, 20], 'rules': [{'id': 'empty', 'range': [8, 8], 'priority': 1, 'action': 'x'}]}}, {'name': 'covered_length_excludes_gap_segments', 'payload': {'limits': [0, 100], 'rules': [{'id': 'left', 'range': [0, 10], 'priority': 1, 'action': 'x'}, {'id': 'right', 'range': [90, 100], 'priority': 1, 'action': 'x'}]}}, {'name': 'three_way_partition_is_deterministic', 'payload': {'limits': [0, 12], 'rules': [{'id': 'a', 'range': [0, 8], 'priority': 1, 'action': 'a'}, {'id': 'b', 'range': [4, 12], 'priority': 2, 'action': 'b'}, {'id': 'c', 'range': [6, 10], 'priority': 3, 'action': 'c'}]}}]
CASE_MAP = {case["name"]: case["payload"] for case in CASES}
SUMMARY_KEYS = ['covered_length', 'gap_count', 'segment_count', 'shadowed_count']


def solve_payload(payload: dict) -> dict:
    limit = payload.get("limits", [0, 0])
    start_limit, end_limit = int(limit[0]), int(limit[1])
    rules = payload.get("rules", [])
    errors = []
    endpoints = {start_limit, end_limit}
    normalized = []
    for pos, rule in enumerate(rules):
        start, end = int(rule.get("range", [0, 0])[0]), int(rule.get("range", [0, 0])[1])
        rid = str(rule.get("id", pos))
        if start < start_limit or end > end_limit or start >= end:
            errors.append({"code": "bad_range", "path": f"rules[{pos}]", "detail": rid})
            continue
        endpoints.update([start, end])
        normalized.append({"id": rid, "start": start, "end": end, "priority": int(rule.get("priority", 0)), "action": str(rule.get("action", "deny")), "pos": pos})

    segments = []
    winners = set()
    points = sorted(endpoints)
    for a, b in zip(points, points[1:]):
        if a == b:
            continue
        active = [r for r in normalized if r["start"] <= a and b <= r["end"]]
        if not active:
            segments.append({"start": a, "end": b, "action": "gap", "rule_id": None})
            continue
        active.sort(key=lambda r: (-r["priority"], r["pos"], r["id"]))
        win = active[0]
        winners.add(win["id"])
        if segments and segments[-1]["action"] == win["action"] and segments[-1]["rule_id"] == win["id"] and segments[-1]["end"] == a:
            segments[-1]["end"] = b
        else:
            segments.append({"start": a, "end": b, "action": win["action"], "rule_id": win["id"]})

    shadowed = [r["id"] for r in normalized if r["id"] not in winners]
    for rid in shadowed:
        errors.append({"code": "shadowed_rule", "path": "rules", "detail": rid})
    covered = sum(seg["end"] - seg["start"] for seg in segments if seg["action"] != "gap")
    gaps = sum(1 for seg in segments if seg["action"] == "gap")
    summary = {"covered_length": covered, "gap_count": gaps, "shadowed_count": len(shadowed), "segment_count": len(segments)}
    return {"valid": not errors, "summary": summary, "items": segments, "errors": errors}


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

def test_highest_priority_rule_wins_overlap(tmp_path: Path) -> None:
    _check_case(tmp_path, 'highest_priority_rule_wins_overlap')

def test_earlier_rule_wins_priority_tie(tmp_path: Path) -> None:
    _check_case(tmp_path, 'earlier_rule_wins_priority_tie')

def test_gaps_are_emitted(tmp_path: Path) -> None:
    _check_case(tmp_path, 'gaps_are_emitted')

def test_adjacent_segments_merge_for_same_winner(tmp_path: Path) -> None:
    _check_case(tmp_path, 'adjacent_segments_merge_for_same_winner')

def test_shadowed_rule_is_reported(tmp_path: Path) -> None:
    _check_case(tmp_path, 'shadowed_rule_is_reported')

def test_bad_range_outside_limits_is_reported(tmp_path: Path) -> None:
    _check_case(tmp_path, 'bad_range_outside_limits_is_reported')

def test_bad_empty_range_is_reported(tmp_path: Path) -> None:
    _check_case(tmp_path, 'bad_empty_range_is_reported')

def test_covered_length_excludes_gap_segments(tmp_path: Path) -> None:
    _check_case(tmp_path, 'covered_length_excludes_gap_segments')

def test_three_way_partition_is_deterministic(tmp_path: Path) -> None:
    _check_case(tmp_path, 'three_way_partition_is_deterministic')

