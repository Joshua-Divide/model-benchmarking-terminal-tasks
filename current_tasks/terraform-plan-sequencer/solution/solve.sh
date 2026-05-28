#!/usr/bin/env bash
# harbor-task terraform-plan-sequencer
set -euo pipefail

script_dir="$(cd "$(dirname "$0")" && pwd)"
task_root=""
for candidate in "$PWD" "$script_dir/.." "/workspace" "/app" "/task"; do
  if [ -f "$candidate/tfseq/sequence.py" ]; then
    task_root="$(cd "$candidate" && pwd)"
    break
  fi
done
if [ -z "$task_root" ]; then
  echo "could not locate task root containing tfseq/sequence.py" >&2
  exit 1
fi

cd "$task_root"
cat > tfseq/sequence.py <<'PYCODE'
from __future__ import annotations

import json
import sys
from typing import Any


def sequence_plan(payload: dict[str, Any]) -> dict[str, Any]:
    resources = payload.get("resources", []) or []
    errors: list[dict[str, Any]] = []

    seen: set[str] = set()
    dupes: set[str] = set()
    for r in resources:
        a = r["address"]
        if a in seen:
            dupes.add(a)
            errors.append({"kind": "duplicate_address", "detail": a})
        seen.add(a)

    by_addr: dict[str, dict[str, Any]] = {}
    for r in resources:
        if r["address"] in by_addr:
            continue
        by_addr[r["address"]] = dict(r)

    # unknown_dependency
    for r in resources:
        for ref_list in (r.get("depends_on", []), r.get("references", []), r.get("triggers_replace", [])):
            for ref in ref_list or []:
                if ref not in by_addr:
                    errors.append({"kind": "unknown_dependency", "detail": f"{r['address']}->{ref}"})

    if errors:
        return {"steps": [], "cascaded_replaces": [], "errors": errors, "valid": False}

    # Cascade triggers_replace to fixed point
    actions = {a: by_addr[a]["action"] for a in by_addr}
    input_order = [r["address"] for r in resources]
    cascaded: list[str] = []
    changed = True
    while changed:
        changed = False
        for addr in input_order:
            if actions[addr] == "replace":
                for target in by_addr[addr].get("triggers_replace", []) or []:
                    if actions[target] != "replace":
                        actions[target] = "replace"
                        if target not in cascaded:
                            cascaded.append(target)
                        changed = True

    # Cycle detection on union edges (depends_on ∪ references) among non-no-op
    edges: dict[str, set[str]] = {a: set() for a in by_addr}
    for addr, r in by_addr.items():
        for d in (r.get("depends_on", []) or []) + (r.get("references", []) or []):
            edges[addr].add(d)

    visited: dict[str, int] = {}  # 0=unvisited 1=on-stack 2=done
    cycle_nodes: list[str] = []

    def dfs(node: str, path: list[str]) -> bool:
        if visited.get(node, 0) == 1:
            i = path.index(node)
            cycle_nodes.extend(path[i:])
            return True
        if visited.get(node, 0) == 2:
            return False
        visited[node] = 1
        path.append(node)
        for nb in sorted(edges[node]):
            if dfs(nb, path):
                return True
        path.pop()
        visited[node] = 2
        return False

    has_cycle = False
    for a in sorted(by_addr):
        if visited.get(a, 0) == 0:
            if dfs(a, []):
                has_cycle = True
                break

    if has_cycle:
        return {
            "steps": [],
            "cascaded_replaces": cascaded,
            "errors": [{"kind": "cycle", "detail": min(cycle_nodes)}],
            "valid": False,
        }

    # Build per-op DAG
    OPS = {  # action -> list of (op_kind, ...)
        "create": ["create"],
        "update": ["update"],
        "delete": ["delete"],
        "no-op": [],
        "replace": ["create", "delete"],
    }

    nodes: list[tuple[str, str]] = []
    node_set: set[tuple[str, str]] = set()
    for addr in input_order:
        for op in OPS[actions[addr]]:
            nodes.append((addr, op))
            node_set.add((addr, op))

    graph: dict[tuple[str, str], set[tuple[str, str]]] = {n: set() for n in nodes}  # u -> {v} : u must come before v
    indeg: dict[tuple[str, str], int] = {n: 0 for n in nodes}

    def add_edge(u, v):
        if u not in node_set or v not in node_set:
            return
        if v not in graph[u]:
            graph[u].add(v)
            indeg[v] += 1

    for addr in input_order:
        r = by_addr[addr]
        deps = list(dict.fromkeys((r.get("depends_on", []) or []) + (r.get("references", []) or [])))
        my_action = actions[addr]

        # create/update of self depends on create/update of deps
        for dep in deps:
            for self_op in ("create", "update"):
                if (addr, self_op) in node_set:
                    for dep_op in ("create", "update"):
                        if (dep, dep_op) in node_set:
                            add_edge((dep, dep_op), (addr, self_op))

        # delete of self must come before delete of deps (reverse dep)
        if (addr, "delete") in node_set:
            for dep in deps:
                if (dep, "delete") in node_set:
                    add_edge((addr, "delete"), (dep, "delete"))

        # replace intra-resource ordering
        if my_action == "replace":
            cbd = bool(r.get("create_before_destroy", False))
            if cbd:
                add_edge((addr, "create"), (addr, "delete"))
            else:
                add_edge((addr, "delete"), (addr, "create"))

        # For replace with CBD: dependents' create wait on this create
        if my_action == "replace" and bool(r.get("create_before_destroy", False)):
            for other_addr in input_order:
                if other_addr == addr:
                    continue
                o = by_addr[other_addr]
                if addr in (o.get("depends_on", []) or []) + (o.get("references", []) or []):
                    if (other_addr, "create") in node_set:
                        add_edge((addr, "create"), (other_addr, "create"))

    # Kahn waves
    op_order = {"create": 0, "delete": 1, "update": 2}
    remaining = dict(indeg)
    steps: list[list[dict[str, str]]] = []
    placed: set[tuple[str, str]] = set()
    while len(placed) < len(nodes):
        wave = [n for n in nodes if n not in placed and remaining[n] == 0]
        if not wave:
            # Shouldn't happen given cycle detection upstream, but guard.
            errors.append({"kind": "cycle", "detail": "op-graph"})
            return {"steps": [], "cascaded_replaces": cascaded, "errors": errors, "valid": False}
        wave.sort(key=lambda x: (x[0], op_order[x[1]]))
        steps.append([{"address": a, "op": o} for (a, o) in wave])
        for n in wave:
            placed.add(n)
            for v in graph[n]:
                remaining[v] -= 1

    return {
        "steps": steps,
        "cascaded_replaces": cascaded,
        "errors": [],
        "valid": True,
    }


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 2:
        print("usage: python -m tfseq.sequence INPUT.json OUTPUT.json", file=sys.stderr)
        return 2
    try:
        with open(args[0], encoding="utf-8") as h:
            payload = json.load(h)
        out = sequence_plan(payload)
    except (ValueError, KeyError, TypeError) as exc:
        print(f"sequence error: {exc}", file=sys.stderr)
        return 2
    with open(args[1], "w", encoding="utf-8") as h:
        json.dump(out, h, indent=2, sort_keys=True)
        h.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
PYCODE
