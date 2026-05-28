# harbor-task event-sourced-projection-replayer
from __future__ import annotations

import importlib
import json
import os
import sys
from pathlib import Path

ROOT = Path(os.environ.get("TASK_ROOT", Path(__file__).resolve().parents[1]))
MODULE = "projectionlog.replay"
CASES = [{'name': 'append_after_snapshot_advances_commit', 'payload': {'snapshot': {'last_index': 5, 'last_term': 2}, 'log': [], 'commit_index': 5, 'appends': [{'prev_index': 5, 'prev_term': 2, 'entries': [{'index': 6, 'term': 3, 'command': 'event_sourced_projection_replayer-cmd'}], 'leader_commit': 6}]}}, {'name': 'stale_entries_at_snapshot_are_ignored', 'payload': {'snapshot': {'last_index': 3, 'last_term': 1}, 'log': [{'index': 2, 'term': 1, 'command': 'old'}, {'index': 4, 'term': 2, 'command': 'keep'}], 'commit_index': 3, 'appends': []}}, {'name': 'prev_mismatch_rejects_append', 'payload': {'snapshot': {'last_index': 10, 'last_term': 4}, 'log': [{'index': 11, 'term': 4, 'command': 'x'}], 'commit_index': 10, 'appends': [{'prev_index': 11, 'prev_term': 99, 'entries': [{'index': 12, 'term': 5, 'command': 'bad'}], 'leader_commit': 12}]}}, {'name': 'term_conflict_truncates_suffix', 'payload': {'snapshot': {'last_index': 1, 'last_term': 1}, 'log': [{'index': 2, 'term': 2, 'command': 'a'}, {'index': 3, 'term': 2, 'command': 'b'}, {'index': 4, 'term': 2, 'command': 'c'}], 'commit_index': 1, 'appends': [{'prev_index': 1, 'prev_term': 1, 'entries': [{'index': 2, 'term': 3, 'command': 'A'}, {'index': 3, 'term': 3, 'command': 'B'}], 'leader_commit': 3}]}}, {'name': 'idempotent_existing_entry_is_kept', 'payload': {'snapshot': {'last_index': 7, 'last_term': 2}, 'log': [{'index': 8, 'term': 2, 'command': 'same'}], 'commit_index': 7, 'appends': [{'prev_index': 7, 'prev_term': 2, 'entries': [{'index': 8, 'term': 2, 'command': 'ignored'}, {'index': 9, 'term': 2, 'command': 'event_sourced_projection_replayer-next'}], 'leader_commit': 9}]}}, {'name': 'entry_gap_is_reported', 'payload': {'snapshot': {'last_index': 1, 'last_term': 1}, 'log': [], 'commit_index': 1, 'appends': [{'prev_index': 1, 'prev_term': 1, 'entries': [{'index': 3, 'term': 2, 'command': 'gap'}], 'leader_commit': 3}]}}, {'name': 'base_log_gap_is_reported', 'payload': {'snapshot': {'last_index': 4, 'last_term': 2}, 'log': [{'index': 6, 'term': 2, 'command': 'late'}], 'commit_index': 4, 'appends': []}}, {'name': 'commit_never_exceeds_last_index', 'payload': {'snapshot': {'last_index': 2, 'last_term': 1}, 'log': [], 'commit_index': 2, 'appends': [{'prev_index': 2, 'prev_term': 1, 'entries': [{'index': 3, 'term': 2, 'command': 'one'}], 'leader_commit': 99}]}}, {'name': 'multiple_appends_are_applied_in_order', 'payload': {'snapshot': {'last_index': 20, 'last_term': 8}, 'log': [], 'commit_index': 20, 'appends': [{'prev_index': 20, 'prev_term': 8, 'entries': [{'index': 21, 'term': 9, 'command': 'a'}], 'leader_commit': 20}, {'prev_index': 21, 'prev_term': 9, 'entries': [{'index': 22, 'term': 9, 'command': 'b'}], 'leader_commit': 22}]}}]
CASE_MAP = {case["name"]: case["payload"] for case in CASES}
SUMMARY_KEYS = ['commit_index', 'last_index', 'last_term', 'log_length']


def solve_payload(payload: dict) -> dict:
    snapshot = payload.get("snapshot", {}) or {}
    base_index = int(snapshot.get("last_index", 0))
    base_term = int(snapshot.get("last_term", 0))
    log = [dict(entry) for entry in payload.get("log", [])]
    appends = payload.get("appends", [])
    errors = []
    commit_index = min(int(payload.get("commit_index", base_index)), base_index + len(log))

    log = [e for e in log if int(e.get("index", 0)) > base_index]
    log.sort(key=lambda e: int(e["index"]))
    expected = base_index + 1
    cleaned = []
    for entry in log:
        idx = int(entry.get("index", 0))
        if idx != expected:
            errors.append({"code": "log_gap", "path": f"log[{idx}]", "detail": f"expected {expected}"})
            expected = idx
        cleaned.append({"index": idx, "term": int(entry["term"]), "command": str(entry.get("command", ""))})
        expected = idx + 1
    log = cleaned

    def term_at(index):
        if index == base_index:
            return base_term
        for entry in log:
            if entry["index"] == index:
                return entry["term"]
        return None

    def last_index():
        return log[-1]["index"] if log else base_index

    for apos, append in enumerate(appends):
        prev_index = int(append.get("prev_index", -1))
        prev_term = int(append.get("prev_term", -1))
        if prev_index < base_index or term_at(prev_index) != prev_term:
            errors.append({"code": "prev_mismatch", "path": f"appends[{apos}]", "detail": f"{prev_index}/{prev_term}"})
            continue
        rejected_gap = False
        for raw in append.get("entries", []):
            entry = {"index": int(raw["index"]), "term": int(raw["term"]), "command": str(raw.get("command", ""))}
            if entry["index"] <= base_index:
                continue
            existing_pos = next((i for i, old in enumerate(log) if old["index"] == entry["index"]), None)
            if existing_pos is not None:
                if log[existing_pos]["term"] == entry["term"]:
                    continue
                del log[existing_pos:]
            if entry["index"] != last_index() + 1:
                errors.append({"code": "entry_gap", "path": f"appends[{apos}].entries[{entry['index']}]", "detail": f"last={last_index()}"})
                rejected_gap = True
                break
            log.append(entry)
        if not rejected_gap:
            commit_index = max(commit_index, min(int(append.get("leader_commit", commit_index)), last_index()))

    summary = {
        "last_index": last_index(),
        "last_term": term_at(last_index()) if last_index() >= base_index else base_term,
        "commit_index": commit_index,
        "log_length": len(log),
    }
    return {"valid": not errors, "summary": summary, "items": log, "errors": errors}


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

def test_append_after_snapshot_advances_commit(tmp_path: Path) -> None:
    _check_case(tmp_path, 'append_after_snapshot_advances_commit')

def test_stale_entries_at_snapshot_are_ignored(tmp_path: Path) -> None:
    _check_case(tmp_path, 'stale_entries_at_snapshot_are_ignored')

def test_prev_mismatch_rejects_append(tmp_path: Path) -> None:
    _check_case(tmp_path, 'prev_mismatch_rejects_append')

def test_term_conflict_truncates_suffix(tmp_path: Path) -> None:
    _check_case(tmp_path, 'term_conflict_truncates_suffix')

def test_idempotent_existing_entry_is_kept(tmp_path: Path) -> None:
    _check_case(tmp_path, 'idempotent_existing_entry_is_kept')

def test_entry_gap_is_reported(tmp_path: Path) -> None:
    _check_case(tmp_path, 'entry_gap_is_reported')

def test_base_log_gap_is_reported(tmp_path: Path) -> None:
    _check_case(tmp_path, 'base_log_gap_is_reported')

def test_commit_never_exceeds_last_index(tmp_path: Path) -> None:
    _check_case(tmp_path, 'commit_never_exceeds_last_index')

def test_multiple_appends_are_applied_in_order(tmp_path: Path) -> None:
    _check_case(tmp_path, 'multiple_appends_are_applied_in_order')

