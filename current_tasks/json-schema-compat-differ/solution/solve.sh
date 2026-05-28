#!/usr/bin/env bash
# harbor-task json-schema-compat-differ
set -euo pipefail

script_dir="$(cd "$(dirname "$0")" && pwd)"
task_root=""
for candidate in "$PWD" "$script_dir/.." "/workspace" "/app" "/task"; do
  if [ -f "$candidate/schemacompat/diff.py" ]; then
    task_root="$(cd "$candidate" && pwd)"
    break
  fi
done

if [ -z "$task_root" ]; then
  echo "could not locate task root containing schemacompat/diff.py" >&2
  exit 1
fi

cd "$task_root"
cat > schemacompat/diff.py <<'PYCODE'
from __future__ import annotations

import json
import sys
from typing import Any


SCALAR = (str, int, float, bool, type(None))


def token(part: str) -> str:
    return part.replace("~", "~0").replace("/", "~1")


def path_join(path: str, *parts: str) -> str:
    if not parts:
        return path
    base = "" if path == "/" else path
    return base + "".join("/" + token(p) for p in parts)


def type_set(schema: dict[str, Any]) -> set[str] | None:
    value = schema.get("type")
    if value is None:
        return None
    if isinstance(value, str):
        return {value}
    if isinstance(value, list) and all(isinstance(x, str) for x in value):
        return set(value)
    raise ValueError("type must be a string or list of strings")


def scalar_key(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def note(target: list[dict[str, str]], path: str, kind: str, detail: str) -> None:
    target.append({"path": path, "kind": kind, "detail": detail})


def compare(old: dict[str, Any], new: dict[str, Any], path: str, breaking: list[dict[str, str]], warnings: list[dict[str, str]]) -> None:
    old_types = type_set(old)
    new_types = type_set(new)
    if old_types is not None and new_types is not None:
        removed = sorted(old_types - new_types)
        added = sorted(new_types - old_types)
        if removed:
            note(breaking, path, "type_narrowed", "removed accepted types: " + ", ".join(removed))
        if added:
            note(warnings, path, "type_widened", "added accepted types: " + ", ".join(added))

    compare_enum_const(old, new, path, breaking, warnings)
    compare_required(old, new, path, breaking, warnings)
    compare_properties(old, new, path, breaking, warnings)
    compare_numeric(old, new, path, breaking, warnings)
    compare_lengths(old, new, path, breaking, warnings)
    compare_pattern_format_unique(old, new, path, breaking, warnings)
    compare_items(old, new, path, breaking, warnings)


def compare_enum_const(old: dict[str, Any], new: dict[str, Any], path: str, breaking: list[dict[str, str]], warnings: list[dict[str, str]]) -> None:
    old_enum = old.get("enum")
    new_enum = new.get("enum")
    if old_enum is not None and not isinstance(old_enum, list):
        raise ValueError("enum must be a list")
    if new_enum is not None and not isinstance(new_enum, list):
        raise ValueError("enum must be a list")
    if old_enum is not None and new_enum is not None:
        old_values = {scalar_key(v): v for v in old_enum}
        new_values = {scalar_key(v): v for v in new_enum}
        removed = [old_values[k] for k in sorted(old_values.keys() - new_values.keys())]
        added = [new_values[k] for k in sorted(new_values.keys() - old_values.keys())]
        if removed:
            note(breaking, path, "enum_value_removed", "removed values: " + ", ".join(scalar_key(v) for v in removed))
        if added:
            note(warnings, path, "enum_value_added", "added values: " + ", ".join(scalar_key(v) for v in added))
    elif old_enum is None and new_enum is not None:
        note(breaking, path, "enum_added", "new enum restricts previously accepted values")
    elif old_enum is not None and new_enum is None:
        note(warnings, path, "enum_removed", "enum constraint removed")
    if "const" in new and "const" not in old:
        note(breaking, path, "const_added", "new const restricts previously accepted values")
    elif "const" in old and "const" in new and scalar_key(old["const"]) != scalar_key(new["const"]):
        note(breaking, path, "const_changed", f"{scalar_key(old['const'])} -> {scalar_key(new['const'])}")
    elif "const" in old and "const" not in new:
        note(warnings, path, "const_removed", "const constraint removed")


def compare_required(old: dict[str, Any], new: dict[str, Any], path: str, breaking: list[dict[str, str]], warnings: list[dict[str, str]]) -> None:
    old_req = set(old.get("required", []))
    new_req = set(new.get("required", []))
    added = sorted(new_req - old_req)
    removed = sorted(old_req - new_req)
    if added:
        note(breaking, path, "required_added", "new required properties: " + ", ".join(added))
    if removed:
        note(warnings, path, "required_removed", "removed required properties: " + ", ".join(removed))


def additional(schema: dict[str, Any]) -> Any:
    return schema.get("additionalProperties", True)


def compare_properties(old: dict[str, Any], new: dict[str, Any], path: str, breaking: list[dict[str, str]], warnings: list[dict[str, str]]) -> None:
    old_props = old.get("properties", {})
    new_props = new.get("properties", {})
    if old_props is None:
        old_props = {}
    if new_props is None:
        new_props = {}
    if not isinstance(old_props, dict) or not isinstance(new_props, dict):
        raise ValueError("properties must be objects")
    old_add = additional(old)
    new_add = additional(new)
    if old_add is not False and new_add is False:
        note(breaking, path, "closed_object", "new schema rejects additional properties")
    for name in sorted(old_props.keys() & new_props.keys()):
        if not isinstance(old_props[name], dict) or not isinstance(new_props[name], dict):
            raise ValueError("property schemas must be objects")
        compare(old_props[name], new_props[name], path_join(path, "properties", name), breaking, warnings)
    for name in sorted(old_props.keys() - new_props.keys()):
        if new_add is False:
            note(breaking, path_join(path, "properties", name), "property_removed", "declared property is rejected by closed new object")
        else:
            note(warnings, path_join(path, "properties", name), "property_schema_removed", "declared property schema removed")
    if isinstance(old_add, dict) and isinstance(new_add, dict):
        compare(old_add, new_add, path_join(path, "additionalProperties"), breaking, warnings)


def compare_numeric(old: dict[str, Any], new: dict[str, Any], path: str, breaking: list[dict[str, str]], warnings: list[dict[str, str]]) -> None:
    for key, kind_break, kind_warn, tighter in (
        ("minimum", "minimum_increased", "minimum_loosened", lambda o, n: n > o),
        ("maximum", "maximum_decreased", "maximum_loosened", lambda o, n: n < o),
    ):
        if key in old and key in new:
            if tighter(old[key], new[key]):
                note(breaking, path, kind_break, f"{old[key]} -> {new[key]}")
            elif old[key] != new[key]:
                note(warnings, path, kind_warn, f"{old[key]} -> {new[key]}")
        elif key not in old and key in new:
            note(breaking, path, kind_break, f"added {key} {new[key]}")
        elif key in old and key not in new:
            note(warnings, path, kind_warn, f"removed {key} {old[key]}")
    if old.get("exclusiveMinimum") is not True and new.get("exclusiveMinimum") is True and old.get("minimum") == new.get("minimum"):
        note(breaking, path, "minimum_exclusivity_tightened", "minimum became exclusive")
    if old.get("exclusiveMaximum") is not True and new.get("exclusiveMaximum") is True and old.get("maximum") == new.get("maximum"):
        note(breaking, path, "maximum_exclusivity_tightened", "maximum became exclusive")
    if "multipleOf" in new and old.get("multipleOf") != new.get("multipleOf"):
        note(breaking, path, "multipleOf_changed", f"{old.get('multipleOf')} -> {new.get('multipleOf')}")
    elif "multipleOf" in old and "multipleOf" not in new:
        note(warnings, path, "multipleOf_removed", f"removed multipleOf {old['multipleOf']}")


def compare_lengths(old: dict[str, Any], new: dict[str, Any], path: str, breaking: list[dict[str, str]], warnings: list[dict[str, str]]) -> None:
    for key, break_kind, warn_kind, tighter in (
        ("minLength", "minLength_increased", "minLength_loosened", lambda o, n: n > o),
        ("maxLength", "maxLength_decreased", "maxLength_loosened", lambda o, n: n < o),
        ("minItems", "minItems_increased", "minItems_loosened", lambda o, n: n > o),
        ("maxItems", "maxItems_decreased", "maxItems_loosened", lambda o, n: n < o),
    ):
        if key in old and key in new:
            if tighter(old[key], new[key]):
                note(breaking, path, break_kind, f"{old[key]} -> {new[key]}")
            elif old[key] != new[key]:
                note(warnings, path, warn_kind, f"{old[key]} -> {new[key]}")
        elif key not in old and key in new:
            note(breaking, path, break_kind, f"added {key} {new[key]}")
        elif key in old and key not in new:
            note(warnings, path, warn_kind, f"removed {key} {old[key]}")


def compare_pattern_format_unique(old: dict[str, Any], new: dict[str, Any], path: str, breaking: list[dict[str, str]], warnings: list[dict[str, str]]) -> None:
    for key in ("pattern", "format"):
        if key in new and key not in old:
            note(breaking, path, f"{key}_added", f"added {key} {new[key]}")
        elif key in old and key in new and old[key] != new[key]:
            note(breaking, path, f"{key}_changed", f"{old[key]} -> {new[key]}")
        elif key in old and key not in new:
            note(warnings, path, f"{key}_removed", f"removed {key} {old[key]}")
    if old.get("uniqueItems") is not True and new.get("uniqueItems") is True:
        note(breaking, path, "uniqueItems_added", "array items must now be unique")
    elif old.get("uniqueItems") is True and new.get("uniqueItems") is not True:
        note(warnings, path, "uniqueItems_removed", "unique item constraint removed")


def compare_items(old: dict[str, Any], new: dict[str, Any], path: str, breaking: list[dict[str, str]], warnings: list[dict[str, str]]) -> None:
    if isinstance(old.get("items"), dict) and isinstance(new.get("items"), dict):
        compare(old["items"], new["items"], path_join(path, "items"), breaking, warnings)
    elif "items" in new and "items" not in old:
        note(breaking, path_join(path, "items"), "items_schema_added", "new item schema restricts array contents")
    elif "items" in old and "items" not in new:
        note(warnings, path_join(path, "items"), "items_schema_removed", "item schema removed")


def validate_schema(schema: Any) -> dict[str, Any]:
    if not isinstance(schema, dict):
        raise ValueError("schema must be a JSON object")
    return schema


def diff(old: dict[str, Any], new: dict[str, Any]) -> dict[str, Any]:
    breaking: list[dict[str, str]] = []
    warnings: list[dict[str, str]] = []
    compare(old, new, "/", breaking, warnings)
    breaking.sort(key=lambda item: (item["path"], item["kind"], item["detail"]))
    warnings.sort(key=lambda item: (item["path"], item["kind"], item["detail"]))
    return {
        "compatible": not breaking,
        "breaking_changes": breaking,
        "warnings": warnings,
        "summary": {"breaking_count": len(breaking), "warning_count": len(warnings)},
    }


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 3:
        return 2
    try:
        with open(args[0], encoding="utf-8") as handle:
            old = validate_schema(json.load(handle))
        with open(args[1], encoding="utf-8") as handle:
            new = validate_schema(json.load(handle))
        report = diff(old, new)
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        return 2
    with open(args[2], "w", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2, sort_keys=True)
        handle.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
PYCODE
