#!/usr/bin/env bash
# harbor-task finite-element-boundary-applier
set -euo pipefail

script_dir="$(cd "$(dirname "$0")" && pwd)"
target=""
for candidate in "${TASK_ROOT:-}" "$PWD" "$script_dir/.." "/workspace" "/app" "/task"; do
  if [ -n "$candidate" ] && [ -f "$candidate/femboundary/apply.py" ]; then
    target="$candidate/femboundary/apply.py"
    break
  fi
done

if [ -z "$target" ]; then
  echo "could not locate femboundary/apply.py" >&2
  exit 1
fi

cat > "$target" <<'PY'
from __future__ import annotations

import json
import math
import sys
from typing import Any


def round6(value: float) -> float:
    value = round(float(value), 6)
    return 0.0 if value == -0.0 else value


def empty_error(code: str, message: str) -> dict[str, Any]:
    return {
        "ok": False,
        "errors": [{"code": code, "message": message}],
        "dofs": [],
        "modified_stiffness": [],
        "modified_load": [],
        "prescribed": [],
        "applied_loads": [],
    }


def is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def parse_string_list(value: Any) -> list[str] | None:
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        return None
    return list(value)


def validate_unique(items: list[str], duplicate_code: str) -> dict[str, Any] | None:
    seen: set[str] = set()
    for item in items:
        if item in seen:
            return empty_error(duplicate_code, f"duplicate {item}")
        seen.add(item)
    return None


def solve(data: Any) -> dict[str, Any]:
    if not isinstance(data, dict):
        return empty_error("bad_schema", "input must be a JSON object")
    nodes = parse_string_list(data.get("nodes"))
    components = parse_string_list(data.get("components"))
    if nodes is None or components is None or not nodes or not components:
        return empty_error("bad_schema", "nodes and components must be nonempty string lists")
    duplicate = validate_unique(nodes, "duplicate_node") or validate_unique(components, "duplicate_component")
    if duplicate is not None:
        return duplicate

    dofs = [f"{node}.{component}" for node in nodes for component in components]
    dof_index = {dof: i for i, dof in enumerate(dofs)}
    n = len(dofs)
    stiffness_raw = data.get("stiffness")
    if not isinstance(stiffness_raw, list) or len(stiffness_raw) != n:
        return empty_error("bad_stiffness_shape", "stiffness must have one row per DOF")
    stiffness: list[list[float]] = []
    for row in stiffness_raw:
        if not isinstance(row, list) or len(row) != n or not all(is_number(item) for item in row):
            return empty_error("bad_stiffness_shape", "stiffness must be a numeric square matrix")
        stiffness.append([float(item) for item in row])

    node_sets_raw = data.get("node_sets", {})
    if not isinstance(node_sets_raw, dict):
        return empty_error("bad_schema", "node_sets must be an object")
    node_sets: dict[str, list[str]] = {}
    for name, members in node_sets_raw.items():
        if not isinstance(name, str):
            return empty_error("bad_schema", "node set names must be strings")
        parsed = parse_string_list(members)
        if parsed is None:
            return empty_error("bad_schema", f"node set {name} must be a string list")
        for node in parsed:
            if node not in nodes:
                return empty_error("unknown_node", f"unknown node {node} in set {name}")
        node_sets[name] = parsed

    def expand(target: Any) -> tuple[list[int] | None, dict[str, Any] | None]:
        if not isinstance(target, dict):
            return None, empty_error("bad_schema", "target must be an object")
        keys = set(target)
        if keys == {"dof"}:
            dof = target["dof"]
            if not isinstance(dof, str) or "." not in dof:
                return None, empty_error("bad_schema", "dof target must be node.component")
            if dof not in dof_index:
                node, _, component = dof.partition(".")
                if node not in nodes:
                    return None, empty_error("unknown_node", f"unknown node {node}")
                if component not in components:
                    return None, empty_error("unknown_component", f"unknown component {component}")
                return None, empty_error("bad_schema", f"unknown dof {dof}")
            return [dof_index[dof]], None
        if keys == {"node", "component"}:
            node = target["node"]
            component = target["component"]
            if node not in nodes:
                return None, empty_error("unknown_node", f"unknown node {node}")
            if component not in components:
                return None, empty_error("unknown_component", f"unknown component {component}")
            return [dof_index[f"{node}.{component}"]], None
        if keys == {"set", "components"}:
            set_name = target["set"]
            comps = parse_string_list(target["components"])
            if not isinstance(set_name, str):
                return None, empty_error("bad_schema", "set target name must be a string")
            if set_name not in node_sets:
                return None, empty_error("unknown_set", f"unknown set {set_name}")
            if comps is None:
                return None, empty_error("bad_schema", "set target components must be a string list")
            indices: list[int] = []
            for node in node_sets[set_name]:
                for component in components:
                    if component in comps:
                        indices.append(dof_index[f"{node}.{component}"])
            for component in comps:
                if component not in components:
                    return None, empty_error("unknown_component", f"unknown component {component}")
            return indices, None
        return None, empty_error("bad_schema", "target must use dof, node/component, or set/components")

    loads = data.get("loads", [])
    dirichlet = data.get("dirichlet", [])
    if not isinstance(loads, list) or not isinstance(dirichlet, list):
        return empty_error("bad_schema", "loads and dirichlet must be lists")

    force = [0.0] * n
    for item in loads:
        if not isinstance(item, dict) or "target" not in item or not is_number(item.get("value")):
            return empty_error("bad_schema", "each load needs target and numeric value")
        indices, err = expand(item["target"])
        if err is not None:
            return err
        assert indices is not None
        for index in indices:
            force[index] += float(item["value"])

    prescribed_values: dict[int, float] = {}
    for item in dirichlet:
        if not isinstance(item, dict) or "target" not in item or not is_number(item.get("value")):
            return empty_error("bad_schema", "each dirichlet entry needs target and numeric value")
        value = float(item["value"])
        indices, err = expand(item["target"])
        if err is not None:
            return err
        assert indices is not None
        for index in indices:
            if index in prescribed_values and abs(prescribed_values[index] - value) > 1e-9:
                return empty_error("conflicting_dirichlet", f"conflicting value for {dofs[index]}")
            prescribed_values[index] = value

    modified_load = list(force)
    for row_index in range(n):
        for prescribed_index, prescribed_value in prescribed_values.items():
            modified_load[row_index] -= stiffness[row_index][prescribed_index] * prescribed_value

    modified_stiffness = [row[:] for row in stiffness]
    for index, value in prescribed_values.items():
        for j in range(n):
            modified_stiffness[index][j] = 0.0
            modified_stiffness[j][index] = 0.0
        modified_stiffness[index][index] = 1.0
        modified_load[index] = value

    applied_loads = [{"dof": dofs[i], "value": round6(value)} for i, value in enumerate(force) if abs(value) > 1e-12]
    prescribed = [{"dof": dofs[i], "value": round6(prescribed_values[i])} for i in range(n) if i in prescribed_values]
    return {
        "ok": True,
        "errors": [],
        "dofs": dofs,
        "modified_stiffness": [[round6(value) for value in row] for row in modified_stiffness],
        "modified_load": [round6(value) for value in modified_load],
        "prescribed": prescribed,
        "applied_loads": applied_loads,
    }


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv if argv is None else argv)
    if len(args) != 3:
        print("usage: python -m femboundary.apply INPUT.json OUTPUT.json", file=sys.stderr)
        return 2
    try:
        with open(args[1], "r", encoding="utf-8") as handle:
            data = json.load(handle)
        result = solve(data)
    except Exception as exc:
        result = empty_error("bad_schema", str(exc))
    with open(args[2], "w", encoding="utf-8") as handle:
        json.dump(result, handle, sort_keys=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
PY
