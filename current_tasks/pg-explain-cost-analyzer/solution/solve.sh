#!/usr/bin/env bash
# harbor-task pg-explain-cost-analyzer
set -euo pipefail

script_dir="$(cd "$(dirname "$0")" && pwd)"
task_root=""
for candidate in "$PWD" "$script_dir/.." "/workspace" "/app" "/task"; do
  if [ -f "$candidate/pgcost/analyze.py" ]; then
    task_root="$(cd "$candidate" && pwd)"
    break
  fi
done
if [ -z "$task_root" ]; then
  echo "could not locate task root containing pgcost/analyze.py" >&2
  exit 1
fi

cd "$task_root"
cat > pgcost/analyze.py <<'PYCODE'
from __future__ import annotations

import json
import sys
from typing import Any


def analyze(payload: dict[str, Any]) -> dict[str, Any]:
    plan = payload["plan"]
    th = payload.get("thresholds", {}) or {}
    blowup_factor = float(th.get("row_blowup_factor", 5.0))
    hot_pct = float(th.get("hot_cost_pct", 50.0))

    errors: list[dict[str, Any]] = []

    nodes_info: list[dict[str, Any]] = []
    blowup_records: list[dict[str, Any]] = []

    def walk(n: dict[str, Any], depth: int, path: list[str]):
        node_type = n["Node Type"]
        total = float(n["Total Cost"])
        path = path + [node_type]
        if total < 0:
            errors.append({"kind": "negative_cost", "detail": "->".join(path)})
        children = n.get("Plans", []) or []
        for c in children:
            walk(c, depth + 1, path)
        children_sum = sum(float(c["Total Cost"]) for c in children)
        if children_sum > total + 1e-9:
            errors.append({"kind": "child_exceeds_parent_total", "detail": "->".join(path)})
        self_cost = max(0.0, total - children_sum)
        if bool(n.get("Parallel Aware", False)) and int(n.get("Workers Planned", 0)) > 0:
            self_cost = self_cost / (int(n["Workers Planned"]) + 1)
        nodes_info.append({
            "node_type": node_type,
            "self_cost": self_cost,
            "depth": depth,
            "path": list(path),
        })
        plan_rows = int(n.get("Plan Rows", 0) or 0)
        actual_rows = int(n.get("Actual Rows", 0) or 0)
        if plan_rows > 0:
            ratio = actual_rows / plan_rows
            if ratio >= blowup_factor:
                blowup_records.append({
                    "node_type": node_type,
                    "planned": plan_rows,
                    "actual": actual_rows,
                    "ratio": round(ratio, 2),
                    "path": list(path),
                })

    walk(plan, 0, [])

    subtree_total = sum(ni["self_cost"] for ni in nodes_info)
    max_depth = max((ni["depth"] for ni in nodes_info), default=0)

    hot_nodes: list[dict[str, Any]] = []
    if subtree_total > 0:
        for ni in nodes_info:
            if ni["self_cost"] <= 0:
                continue
            share = 100.0 * ni["self_cost"] / subtree_total
            if share >= hot_pct:
                hot_nodes.append({
                    "node_type": ni["node_type"],
                    "self_cost": round(ni["self_cost"], 2),
                    "share_pct": round(share, 2),
                    "path": list(ni["path"]),
                })

    blowup_records.sort(key=lambda b: (-b["ratio"], b["path"]))
    hot_nodes.sort(key=lambda h: (-h["share_pct"], h["path"]))

    return {
        "total_cost": float(plan["Total Cost"]),
        "subtree_total_adjusted": round(subtree_total, 4),
        "max_depth": max_depth,
        "blowups": blowup_records,
        "hot_nodes": hot_nodes,
        "errors": errors,
        "valid": not errors,
    }


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 2:
        print("usage: python -m pgcost.analyze INPUT.json OUTPUT.json", file=sys.stderr)
        return 2
    try:
        with open(args[0], encoding="utf-8") as h:
            payload = json.load(h)
        out = analyze(payload)
    except (ValueError, KeyError, TypeError) as exc:
        print(f"analyze error: {exc}", file=sys.stderr)
        return 2
    with open(args[1], "w", encoding="utf-8") as h:
        json.dump(out, h, indent=2, sort_keys=True)
        h.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
PYCODE
