# harbor-task json-schema-compat-differ
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(os.environ.get("TASK_ROOT", Path(__file__).resolve().parents[1]))


def run_diff(tmp_path: Path, old: dict, new: dict) -> dict:
    old_path = tmp_path / "old.json"
    new_path = tmp_path / "new.json"
    out_path = tmp_path / "out.json"
    old_path.write_text(json.dumps(old), encoding="utf-8")
    new_path.write_text(json.dumps(new), encoding="utf-8")
    proc = subprocess.run(
        [sys.executable, "-m", "schemacompat.diff", str(old_path), str(new_path), str(out_path)],
        cwd=ROOT,
        env={**os.environ, "PYTHONPATH": str(ROOT)},
        text=True,
        capture_output=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    return json.loads(out_path.read_text(encoding="utf-8"))


def kinds(report: dict, section: str = "breaking_changes") -> set[str]:
    return {item["kind"] for item in report[section]}


def test_identical_schema_is_compatible(tmp_path: Path) -> None:
    schema = {"type": "object", "required": ["id"], "properties": {"id": {"type": "string"}}}
    out = run_diff(tmp_path, schema, schema)
    assert out["compatible"] is True
    assert out["summary"] == {"breaking_count": 0, "warning_count": 0}


def test_type_narrowing_is_breaking(tmp_path: Path) -> None:
    out = run_diff(tmp_path, {"type": ["string", "null"]}, {"type": "string"})
    assert out["compatible"] is False
    assert kinds(out) == {"type_narrowed"}
    assert out["breaking_changes"][0]["path"] == "/"


def test_type_widening_is_warning(tmp_path: Path) -> None:
    out = run_diff(tmp_path, {"type": "string"}, {"type": ["string", "null"]})
    assert out["compatible"] is True
    assert kinds(out, "warnings") == {"type_widened"}


def test_adding_required_property_breaks_nested_object(tmp_path: Path) -> None:
    old = {"type": "object", "properties": {"profile": {"type": "object", "properties": {"name": {"type": "string"}}}}}
    new = {"type": "object", "properties": {"profile": {"type": "object", "required": ["name"], "properties": {"name": {"type": "string"}}}}}
    out = run_diff(tmp_path, old, new)
    assert out["breaking_changes"] == [
        {"path": "/properties/profile", "kind": "required_added", "detail": "new required properties: name"}
    ]


def test_removed_required_property_is_warning(tmp_path: Path) -> None:
    out = run_diff(tmp_path, {"type": "object", "required": ["id"]}, {"type": "object"})
    assert out["compatible"] is True
    assert kinds(out, "warnings") == {"required_removed"}


def test_enum_removed_value_breaks_and_added_value_warns(tmp_path: Path) -> None:
    out = run_diff(tmp_path, {"enum": ["draft", "sent"]}, {"enum": ["draft", "archived"]})
    assert out["compatible"] is False
    assert kinds(out) == {"enum_value_removed"}
    assert kinds(out, "warnings") == {"enum_value_added"}


def test_numeric_bounds_detect_tightening_and_loosening(tmp_path: Path) -> None:
    out = run_diff(tmp_path, {"type": "number", "minimum": 0, "maximum": 100}, {"type": "number", "minimum": 10, "maximum": 120})
    assert kinds(out) == {"minimum_increased"}
    assert kinds(out, "warnings") == {"maximum_loosened"}


def test_exclusive_bound_at_same_value_is_breaking(tmp_path: Path) -> None:
    out = run_diff(tmp_path, {"type": "number", "minimum": 5}, {"type": "number", "minimum": 5, "exclusiveMinimum": True})
    assert kinds(out) == {"minimum_exclusivity_tightened"}


def test_string_constraints_are_compared(tmp_path: Path) -> None:
    old = {"type": "string", "minLength": 2, "maxLength": 12}
    new = {"type": "string", "minLength": 3, "maxLength": 10, "pattern": "^[A-Z]+$"}
    out = run_diff(tmp_path, old, new)
    assert kinds(out) == {"minLength_increased", "maxLength_decreased", "pattern_added"}


def test_closing_object_and_removed_property_schema_are_breaking(tmp_path: Path) -> None:
    old = {"type": "object", "properties": {"legacy": {"type": "string"}}}
    new = {"type": "object", "additionalProperties": False}
    out = run_diff(tmp_path, old, new)
    assert ("closed_object", "property_removed") == tuple(item["kind"] for item in out["breaking_changes"])


def test_array_item_schema_and_unique_items_are_checked(tmp_path: Path) -> None:
    old = {"type": "array", "items": {"type": ["integer", "string"]}, "uniqueItems": False}
    new = {"type": "array", "items": {"type": "integer"}, "uniqueItems": True}
    out = run_diff(tmp_path, old, new)
    assert {item["path"]: item["kind"] for item in out["breaking_changes"]} == {
        "/items": "type_narrowed",
        "/": "uniqueItems_added",
    }


def test_json_pointer_escaping_and_sorted_output(tmp_path: Path) -> None:
    old = {"type": "object", "properties": {"a/b~c": {"type": ["string", "null"]}, "z": {"enum": [1, 2]}}}
    new = {"type": "object", "properties": {"a/b~c": {"type": "string"}, "z": {"enum": [1]}}}
    out = run_diff(tmp_path, old, new)
    assert [item["path"] for item in out["breaking_changes"]] == ["/properties/a~1b~0c", "/properties/z"]


def test_malformed_schema_exits_two_without_output(tmp_path: Path) -> None:
    old_path = tmp_path / "old.json"
    new_path = tmp_path / "new.json"
    out_path = tmp_path / "out.json"
    old_path.write_text("[]", encoding="utf-8")
    new_path.write_text("{}", encoding="utf-8")
    proc = subprocess.run(
        [sys.executable, "-m", "schemacompat.diff", str(old_path), str(new_path), str(out_path)],
        cwd=ROOT,
        env={**os.environ, "PYTHONPATH": str(ROOT)},
        check=False,
    )
    assert proc.returncode == 2
    assert not out_path.exists()
