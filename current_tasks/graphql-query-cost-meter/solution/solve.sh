# harbor-task graphql-query-cost-meter
#!/usr/bin/env bash
set -euo pipefail

script_dir="$(cd "$(dirname "$0")" && pwd)"
task_root=""
for candidate in "$PWD" "$script_dir/.." "/workspace" "/app" "/task"; do
  if [ -f "$candidate/gqlcost/meter.py" ]; then
    task_root="$(cd "$candidate" && pwd)"
    break
  fi
done
if [ -z "$task_root" ]; then
  echo "could not locate task root containing gqlcost/meter.py" >&2
  exit 1
fi

cd "$task_root"
cat > gqlcost/meter.py <<'PYCODE'
from __future__ import annotations

import json
import sys
from typing import Any


def meter(payload: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise ValueError("payload must be object")
    schema = payload["schema"]
    if not isinstance(schema, dict) or not isinstance(schema.get("types"), dict):
        raise ValueError("schema.types missing")
    types = schema["types"]
    query = payload["query"]
    op = query.get("operation", "query")
    root_type = "Query" if op == "query" else "Mutation" if op == "mutation" else None
    if root_type is None or root_type not in types:
        raise ValueError(f"unknown root type for operation {op!r}")
    fragments = query.get("fragments", {}) or {}
    depth_cap = int(query["depth_cap"])
    selection = query["selection"]

    errors: list[dict[str, Any]] = []
    field_costs: list[dict[str, Any]] = []
    state = {"total": 0, "max_depth": 0}

    def walk(selections: list[dict[str, Any]], parent_type: str, parent_path: str, depth: int, mult: int, frag_chain: tuple[str, ...]) -> None:
        if depth > depth_cap:
            errors.append({"path": parent_path or "<root>", "kind": "depth_exceeded", "detail": f"cap={depth_cap}"})
            return
        type_def = types.get(parent_type)
        if not isinstance(type_def, dict):
            return
        fields = type_def.get("fields", {})
        for sel in selections:
            if "fragment_spread" in sel:
                name = sel["fragment_spread"]
                if name in frag_chain:
                    cycle = " -> ".join(list(frag_chain) + [name])
                    errors.append({"path": parent_path or "<root>", "kind": "fragment_cycle", "detail": cycle})
                    continue
                frag = fragments.get(name)
                if frag is None:
                    errors.append({"path": parent_path or "<root>", "kind": "unknown_fragment", "detail": name})
                    continue
                if frag.get("on") != parent_type:
                    errors.append(
                        {
                            "path": parent_path or "<root>",
                            "kind": "fragment_type_mismatch",
                            "detail": f"expected {parent_type}, got {frag.get('on')}",
                        }
                    )
                    continue
                walk(list(frag.get("selections", [])), parent_type, parent_path, depth, mult, frag_chain + (name,))
                continue
            name = sel["name"]
            alias = sel.get("alias")
            args = sel.get("args", {}) or {}
            children = list(sel.get("selections", []) or [])
            path_seg = alias if alias else name
            path = path_seg if not parent_path else f"{parent_path}.{path_seg}"
            f_def = fields.get(name)
            if f_def is None:
                errors.append({"path": path, "kind": "unknown_field", "detail": name})
                continue
            cost = int(f_def["cost"])
            is_list = bool(f_def["list"])
            multiplier_arg = f_def.get("multiplier_arg")
            inner_mult = 1
            had_multiplier_error = False
            if is_list:
                if multiplier_arg is None or multiplier_arg not in args:
                    errors.append({"path": path, "kind": "missing_multiplier", "detail": multiplier_arg or "<none>"})
                    had_multiplier_error = True
                else:
                    m = args[multiplier_arg]
                    if not isinstance(m, int) or isinstance(m, bool) or m < 1:
                        errors.append({"path": path, "kind": "missing_multiplier", "detail": str(m)})
                        had_multiplier_error = True
                    else:
                        inner_mult = m
            own_self = cost * mult * (inner_mult if not had_multiplier_error else 1)
            state["total"] += own_self
            if depth > state["max_depth"]:
                state["max_depth"] = depth
            child_mult = mult * inner_mult if (is_list and not had_multiplier_error) else mult
            child_field_costs_before = len(field_costs)
            # placeholder entry to ensure traversal order
            entry = {"path": path, "cost": 0}
            field_costs.append(entry)
            total_before_children = state["total"]
            child_type = f_def["type"]
            if child_type in types and children:
                walk(children, child_type, path, depth + 1, child_mult, frag_chain)
            elif children and child_type not in types:
                # scalar with sub-selection; treat as no-op leaf
                pass
            elif not children:
                # scalar leaf — adds nothing to depth measurement beyond this field
                if depth > state["max_depth"]:
                    state["max_depth"] = depth
            added_from_children = state["total"] - total_before_children
            entry["cost"] = own_self + added_from_children
            _ = child_field_costs_before

    walk(list(selection), root_type, "", 1, 1, ())

    return {
        "valid": not errors,
        "total_cost": state["total"],
        "max_depth": state["max_depth"],
        "field_costs": field_costs,
        "errors": errors,
    }


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 2:
        print("usage: python -m gqlcost.meter INPUT.json OUTPUT.json", file=sys.stderr)
        return 2
    try:
        with open(args[0], encoding="utf-8") as handle:
            payload = json.load(handle)
        out = meter(payload)
    except (ValueError, KeyError, TypeError) as exc:
        print(f"meter error: {exc}", file=sys.stderr)
        return 2
    with open(args[1], "w", encoding="utf-8") as handle:
        json.dump(out, handle, indent=2, sort_keys=True)
        handle.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
PYCODE
