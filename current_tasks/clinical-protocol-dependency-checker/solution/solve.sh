# harbor-task clinical-protocol-dependency-checker
#!/usr/bin/env bash
set -euo pipefail

script_dir="$(cd "$(dirname "$0")" && pwd)"
task_root=""
for candidate in "$PWD" "$script_dir/.." "/workspace" "/app" "/task"; do
  if [ -f "$candidate/protocoldep/check.py" ]; then
    task_root="$(cd "$candidate" && pwd)"
    break
  fi
done
if [ -z "$task_root" ]; then
  echo "could not locate task root containing protocoldep/check.py" >&2
  exit 1
fi

cd "$task_root"
cat > protocoldep/check.py <<'PYCODE'
from __future__ import annotations

import json
import sys

from collections import defaultdict


def _toposort(nodes, edges):
    outgoing = defaultdict(list)
    indeg = {node: 0 for node in nodes}
    for a, b in edges:
        if a not in indeg or b not in indeg:
            continue
        outgoing[a].append(b)
        indeg[b] += 1
    ready = sorted([n for n, d in indeg.items() if d == 0])
    order = []
    while ready:
        node = ready.pop(0)
        order.append(node)
        for nxt in sorted(outgoing[node]):
            indeg[nxt] -= 1
            if indeg[nxt] == 0:
                ready.append(nxt)
                ready.sort()
    if len(order) != len(nodes):
        return None
    return order


def solve_payload(payload: dict) -> dict:
    disabled = set(payload.get("disabled", []))
    nodes = sorted(str(n) for n in payload.get("nodes", []) if str(n) not in disabled)
    raw_edges = payload.get("edges", [])
    errors = []
    hard = []
    soft = []
    for pos, edge in enumerate(raw_edges):
        a, b = str(edge.get("from")), str(edge.get("to"))
        if a in disabled or b in disabled:
            continue
        if a not in nodes or b not in nodes:
            errors.append({"code": "unknown_node", "path": f"edges[{pos}]", "detail": f"{a}->{b}"})
            continue
        if edge.get("kind", "hard") == "soft":
            soft.append((a, b, pos))
        else:
            hard.append((a, b))
    if _toposort(nodes, hard) is None:
        return {"valid": False, "summary": {"node_count": len(nodes), "hard_edges": len(hard), "soft_edges_used": 0, "soft_edges_dropped": len(soft)}, "items": [], "errors": errors + [{"code": "hard_cycle", "path": "edges", "detail": "cycle"}]}
    used = []
    dropped = []
    for a, b, pos in soft:
        candidate = hard + used + [(a, b)]
        if _toposort(nodes, candidate) is None:
            dropped.append((a, b, pos))
        else:
            used.append((a, b))
    order = _toposort(nodes, hard + used) or []
    items = [{"position": idx, "id": node} for idx, node in enumerate(order)]
    for a, b, pos in dropped:
        errors.append({"code": "soft_edge_dropped", "path": f"edges[{pos}]", "detail": f"{a}->{b}"})
    summary = {"node_count": len(nodes), "hard_edges": len(hard), "soft_edges_used": len(used), "soft_edges_dropped": len(dropped)}
    return {"valid": not any(e["code"] in {"unknown_node", "hard_cycle"} for e in errors), "summary": summary, "items": items, "errors": errors}


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 2:
        print("usage: python -m protocoldep.check INPUT.json OUTPUT.json", file=sys.stderr)
        return 2
    try:
        with open(args[0], encoding="utf-8") as handle:
            payload = json.load(handle)
        if not isinstance(payload, dict):
            raise ValueError("top-level JSON value must be an object")
        output = solve_payload(payload)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"input error: {exc}", file=sys.stderr)
        return 2
    with open(args[1], "w", encoding="utf-8") as handle:
        json.dump(output, handle, indent=2, sort_keys=True)
        handle.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
PYCODE
