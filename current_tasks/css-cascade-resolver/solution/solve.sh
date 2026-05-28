#!/usr/bin/env bash
# harbor-task css-cascade-resolver
set -euo pipefail

script_dir="$(cd "$(dirname "$0")" && pwd)"
task_root=""
for candidate in "$PWD" "$script_dir/.." "/workspace" "/app" "/task"; do
  if [ -f "$candidate/csscascade/resolve.py" ]; then
    task_root="$(cd "$candidate" && pwd)"
    break
  fi
done
if [ -z "$task_root" ]; then
  echo "could not locate task root containing csscascade/resolve.py" >&2
  exit 1
fi

cd "$task_root"
cat > csscascade/resolve.py <<'PYCODE'
from __future__ import annotations

import json
import sys
from typing import Any


def resolve(payload: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise ValueError("payload must be object")
    layers = payload.get("layers")
    if not isinstance(layers, list):
        raise ValueError("layers missing")
    rules = payload.get("rules", []) or []
    elements = payload.get("elements", []) or []
    query = payload.get("query", []) or []

    layer_index = {name: i for i, name in enumerate(layers)}
    errors: list[dict[str, Any]] = []

    seen_ids: dict[str, int] = {}
    seen_sources: dict[int, str] = {}
    valid_rules: list[dict[str, Any]] = []
    for r in rules:
        rid = r["id"]
        so = int(r["source_order"])
        lay = r.get("layer")
        if rid in seen_ids:
            errors.append({"kind": "duplicate_rule_id", "detail": rid})
        seen_ids[rid] = so
        if so in seen_sources:
            errors.append({"kind": "duplicate_source_order", "detail": f"{seen_sources[so]} <-> {rid}"})
        seen_sources[so] = rid
        if lay is not None and lay not in layer_index:
            errors.append({"kind": "unknown_layer_in_rule", "detail": f"{rid}:{lay}"})
            continue
        valid_rules.append(r)

    def specificity(selector: dict[str, Any]) -> tuple[int, int, int]:
        if selector.get("where"):
            return (0, 0, 0)
        a = 1 if selector.get("id") else 0
        b = len(selector.get("classes") or [])
        tag = selector.get("tag")
        c = 1 if (tag is not None and tag != "*") else 0
        return (a, b, c)

    def matches(selector: dict[str, Any], element: dict[str, Any]) -> bool:
        tag = selector.get("tag")
        if tag is not None and tag != "*" and tag != element["tag"]:
            return False
        need_classes = set(selector.get("classes") or [])
        have_classes = set(element.get("classes") or [])
        if not need_classes.issubset(have_classes):
            return False
        sid = selector.get("id")
        if sid is not None and sid != element.get("element_id"):
            return False
        return True

    resolved: list[dict[str, Any]] = []
    unresolved: list[dict[str, Any]] = []

    for element in elements:
        for prop in query:
            candidates: list[tuple[int, tuple[int, int, int], int, dict[str, Any], dict[str, Any]]] = []
            for r in valid_rules:
                if not matches(r["selector"], element):
                    continue
                for d in r.get("declarations", []) or []:
                    if d["property"] != prop:
                        continue
                    candidates.append((0, specificity(r["selector"]), int(r["source_order"]), r, d))
            if not candidates:
                unresolved.append({"element": element["id"], "property": prop, "reason": "no_match"})
                continue

            n_layers = len(layers)

            def group_key(item):
                _, spec, so, r, d = item
                imp = bool(d["important"])
                lay = r.get("layer")
                if imp:
                    if lay is None:
                        primary = 0
                    else:
                        primary = 1 + layer_index[lay]
                else:
                    if lay is not None:
                        primary = 1 + n_layers + (n_layers - 1 - layer_index[lay])
                    else:
                        primary = 1 + 2 * n_layers
                a, b, c = spec
                return (primary, -a, -b, -c, -so)

            candidates.sort(key=group_key)
            _, spec, _so, winner_rule, winner_decl = candidates[0]
            resolved.append({
                "element": element["id"],
                "property": prop,
                "winner_rule": winner_rule["id"],
                "value": winner_decl["value"],
                "important": bool(winner_decl["important"]),
                "specificity": list(spec),
                "layer": winner_rule.get("layer"),
            })

    return {
        "resolved": resolved,
        "unresolved": unresolved,
        "errors": errors,
        "valid": not errors,
    }


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 2:
        print("usage: python -m csscascade.resolve INPUT.json OUTPUT.json", file=sys.stderr)
        return 2
    try:
        with open(args[0], encoding="utf-8") as h:
            payload = json.load(h)
        out = resolve(payload)
    except (ValueError, KeyError, TypeError) as exc:
        print(f"resolve error: {exc}", file=sys.stderr)
        return 2
    with open(args[1], "w", encoding="utf-8") as h:
        json.dump(out, h, indent=2, sort_keys=True)
        h.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
PYCODE
