# harbor-task feature-flag-causal-rollout-merger
from __future__ import annotations

import importlib
import json
import os
import sys
from pathlib import Path

ROOT = Path(os.environ.get("TASK_ROOT", Path(__file__).resolve().parents[1]))
MODULE = "flagmerge.merge"
CASES = [{'name': 'explicit_remove_tombstones_matching_dot', 'payload': {'adds': [{'id': 'a1', 'element': 'feature_flag_causal_rollout_merger-alpha', 'dot': ['rA', 5]}], 'removes': [{'element': 'feature_flag_causal_rollout_merger-alpha', 'dots': [['rA', 5]], 'seen': {}}], 'frontier': {}}}, {'name': 'vector_clock_remove_covers_seen_dot', 'payload': {'adds': [{'id': 'a1', 'element': 'feature_flag_causal_rollout_merger-beta', 'dot': ['rB', 3]}, {'id': 'a2', 'element': 'feature_flag_causal_rollout_merger-beta', 'dot': ['rC', 2]}], 'removes': [{'element': 'feature_flag_causal_rollout_merger-beta', 'dots': [], 'seen': {'rB': 3}}], 'frontier': {}}}, {'name': 'concurrent_add_survives_remove', 'payload': {'adds': [{'id': 'a1', 'element': 'feature_flag_causal_rollout_merger-gamma', 'dot': ['rA', 1]}, {'id': 'a2', 'element': 'feature_flag_causal_rollout_merger-gamma', 'dot': ['rA', 4]}], 'removes': [{'element': 'feature_flag_causal_rollout_merger-gamma', 'seen': {'rA': 2}, 'dots': []}], 'frontier': {}}}, {'name': 'remove_is_element_scoped', 'payload': {'adds': [{'id': 'a1', 'element': 'feature_flag_causal_rollout_merger-one', 'dot': ['rA', 1]}, {'id': 'a2', 'element': 'feature_flag_causal_rollout_merger-two', 'dot': ['rA', 1]}], 'removes': [{'element': 'feature_flag_causal_rollout_merger-one', 'dots': [['rA', 1]], 'seen': {}}], 'frontier': {}}}, {'name': 'frontier_counts_only_compactable_removed_tags', 'payload': {'adds': [{'id': 'a1', 'element': 'feature_flag_causal_rollout_merger-delta', 'dot': ['rA', 1]}, {'id': 'a2', 'element': 'feature_flag_causal_rollout_merger-delta', 'dot': ['rB', 5]}], 'removes': [{'element': 'feature_flag_causal_rollout_merger-delta', 'seen': {'rA': 2, 'rB': 5}, 'dots': []}], 'frontier': {'rA': 2}}}, {'name': 'duplicate_dot_is_reported', 'payload': {'adds': [{'id': 'a1', 'element': 'feature_flag_causal_rollout_merger-dup', 'dot': ['rZ', 7]}, {'id': 'a2', 'element': 'feature_flag_causal_rollout_merger-dup', 'dot': ['rZ', 7]}], 'removes': [], 'frontier': {}}}, {'name': 'bad_dot_counter_is_invalid', 'payload': {'adds': [{'id': 'a1', 'element': 'feature_flag_causal_rollout_merger-bad', 'dot': ['rZ', 0]}], 'removes': [], 'frontier': {}}}, {'name': 'live_items_are_sorted_by_element_and_dot', 'payload': {'adds': [{'id': 'b', 'element': 'feature_flag_causal_rollout_merger-zeta', 'dot': ['rB', 2]}, {'id': 'a', 'element': 'feature_flag_causal_rollout_merger-alpha', 'dot': ['rA', 9]}, {'id': 'c', 'element': 'feature_flag_causal_rollout_merger-zeta', 'dot': ['rA', 1]}], 'removes': [], 'frontier': {}}}, {'name': 'mixed_explicit_and_seen_removes', 'payload': {'adds': [{'id': 'a1', 'element': 'feature_flag_causal_rollout_merger-mix', 'dot': ['rA', 1]}, {'id': 'a2', 'element': 'feature_flag_causal_rollout_merger-mix', 'dot': ['rB', 2]}, {'id': 'a3', 'element': 'feature_flag_causal_rollout_merger-mix', 'dot': ['rC', 3]}], 'removes': [{'element': 'feature_flag_causal_rollout_merger-mix', 'dots': [['rC', 3]], 'seen': {'rA': 1}}], 'frontier': {'rA': 1, 'rC': 3}}}]
CASE_MAP = {case["name"]: case["payload"] for case in CASES}
SUMMARY_KEYS = ['compactable_tags', 'live_elements', 'live_tags', 'removed_tags']


def _dot_text(dot):
    return f"{dot[0]}:{dot[1]}"


def _seen_covers(seen, dot):
    return int(seen.get(dot[0], 0)) >= int(dot[1])


def solve_payload(payload: dict) -> dict:
    adds = payload.get("adds", [])
    removes = payload.get("removes", [])
    frontier = payload.get("frontier", {}) or {}
    errors = []
    add_by_dot = {}
    add_order = []

    for pos, add in enumerate(adds):
        dot = add.get("dot")
        path = f"adds[{pos}]"
        if not isinstance(dot, list) or len(dot) != 2 or not isinstance(dot[0], str) or not isinstance(dot[1], int) or dot[1] < 1:
            errors.append({"code": "bad_dot", "path": path, "detail": str(dot)})
            continue
        key = tuple(dot)
        if key in add_by_dot:
            errors.append({"code": "duplicate_dot", "path": path, "detail": _dot_text(dot)})
            continue
        add_by_dot[key] = {"element": str(add.get("element", "")), "dot": key}
        add_order.append(key)

    removed = set()
    for pos, rem in enumerate(removes):
        elem = str(rem.get("element", ""))
        explicit = {tuple(d) for d in rem.get("dots", []) if isinstance(d, list) and len(d) == 2}
        seen = rem.get("seen", {}) or {}
        for key, add in add_by_dot.items():
            if add["element"] != elem:
                continue
            if key in explicit or _seen_covers(seen, key):
                removed.add(key)

    live_by_element = {}
    for key in add_order:
        if key not in removed:
            live_by_element.setdefault(add_by_dot[key]["element"], []).append(_dot_text(key))

    compactable = [key for key in removed if _seen_covers(frontier, key)]
    items = [
        {"element": element, "dots": sorted(dots)}
        for element, dots in sorted(live_by_element.items(), key=lambda pair: pair[0])
    ]
    summary = {
        "live_elements": len(items),
        "live_tags": sum(len(item["dots"]) for item in items),
        "removed_tags": len(removed),
        "compactable_tags": len(compactable),
    }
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

def test_explicit_remove_tombstones_matching_dot(tmp_path: Path) -> None:
    _check_case(tmp_path, 'explicit_remove_tombstones_matching_dot')

def test_vector_clock_remove_covers_seen_dot(tmp_path: Path) -> None:
    _check_case(tmp_path, 'vector_clock_remove_covers_seen_dot')

def test_concurrent_add_survives_remove(tmp_path: Path) -> None:
    _check_case(tmp_path, 'concurrent_add_survives_remove')

def test_remove_is_element_scoped(tmp_path: Path) -> None:
    _check_case(tmp_path, 'remove_is_element_scoped')

def test_frontier_counts_only_compactable_removed_tags(tmp_path: Path) -> None:
    _check_case(tmp_path, 'frontier_counts_only_compactable_removed_tags')

def test_duplicate_dot_is_reported(tmp_path: Path) -> None:
    _check_case(tmp_path, 'duplicate_dot_is_reported')

def test_bad_dot_counter_is_invalid(tmp_path: Path) -> None:
    _check_case(tmp_path, 'bad_dot_counter_is_invalid')

def test_live_items_are_sorted_by_element_and_dot(tmp_path: Path) -> None:
    _check_case(tmp_path, 'live_items_are_sorted_by_element_and_dot')

def test_mixed_explicit_and_seen_removes(tmp_path: Path) -> None:
    _check_case(tmp_path, 'mixed_explicit_and_seen_removes')

