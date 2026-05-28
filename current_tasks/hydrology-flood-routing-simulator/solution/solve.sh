#!/usr/bin/env bash
# harbor-task hydrology-flood-routing-simulator
set -euo pipefail

script_dir="$(cd "$(dirname "$0")" && pwd)"
target=""
for candidate in "${TASK_ROOT:-}" "$PWD" "$script_dir/.." "/workspace" "/app" "/task"; do
  if [ -n "$candidate" ] && [ -f "$candidate/floodroute/simulate.py" ]; then
    target="$candidate/floodroute/simulate.py"
    break
  fi
done

if [ -z "$target" ]; then
  echo "could not locate floodroute/simulate.py" >&2
  exit 1
fi

cat > "$target" <<'PY'
from __future__ import annotations

import json
import math
import sys
from collections import deque
from typing import Any


def round6(value: float) -> float:
    value = round(float(value), 6)
    return 0.0 if value == -0.0 else value


def fail(code: str, message: str) -> dict[str, Any]:
    return {"ok": False, "errors": [{"code": code, "message": message}], "hydrographs": {}, "reach_flows": {}, "coefficients": {}, "peaks": [], "terminal_nodes": []}


def is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def peak_record(kind: str, name: str, values: list[float]) -> dict[str, Any]:
    best_index = 0
    best_value = values[0] if values else 0.0
    for index, value in enumerate(values):
        if value > best_value:
            best_index = index
            best_value = value
    return {"id": f"{kind}:{name}", "time_index": best_index, "flow": round6(best_value)}


def solve(data: Any) -> dict[str, Any]:
    if not isinstance(data, dict):
        return fail("bad_schema", "input must be a JSON object")
    dt = data.get("dt_hours")
    timesteps = data.get("timesteps")
    nodes = data.get("nodes")
    reaches_raw = data.get("reaches")
    if not is_number(dt) or dt <= 0:
        return fail("bad_schema", "dt_hours must be positive")
    if not isinstance(timesteps, int) or isinstance(timesteps, bool) or timesteps <= 0:
        return fail("bad_schema", "timesteps must be a positive integer")
    if not isinstance(nodes, list) or not nodes or not all(isinstance(node, str) for node in nodes):
        return fail("bad_schema", "nodes must be a nonempty string list")
    if len(set(nodes)) != len(nodes):
        return fail("duplicate_node", "duplicate node id")
    node_set = set(nodes)
    if not isinstance(reaches_raw, list):
        return fail("bad_schema", "reaches must be a list")

    inflows_raw = data.get("inflows", {})
    if not isinstance(inflows_raw, dict):
        return fail("bad_schema", "inflows must be an object")
    external: dict[str, list[float]] = {node: [0.0] * timesteps for node in nodes}
    for node, hydrograph in inflows_raw.items():
        if node not in node_set:
            return fail("unknown_node", f"unknown inflow node {node}")
        if not isinstance(hydrograph, list) or len(hydrograph) != timesteps:
            return fail("bad_hydrograph_length", f"inflow for {node} must have {timesteps} values")
        if not all(is_number(value) for value in hydrograph):
            return fail("bad_schema", f"inflow for {node} must be numeric")
        external[node] = [float(value) for value in hydrograph]

    reaches: list[dict[str, Any]] = []
    seen_reaches: set[str] = set()
    outgoing: dict[str, list[dict[str, Any]]] = {node: [] for node in nodes}
    indegree = {node: 0 for node in nodes}
    coefficients: dict[str, dict[str, float]] = {}
    for item in reaches_raw:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str) or not isinstance(item.get("from"), str) or not isinstance(item.get("to"), str):
            return fail("bad_schema", "each reach needs id, from, and to")
        rid = item["id"]
        if rid in seen_reaches:
            return fail("duplicate_reach", f"duplicate reach {rid}")
        seen_reaches.add(rid)
        if item["from"] not in node_set or item["to"] not in node_set:
            return fail("unknown_node", f"reach {rid} references an unknown node")
        k = item.get("K_hours")
        x = item.get("X")
        if not is_number(k) or not is_number(x) or k <= 0 or x < 0 or x > 0.5:
            return fail("unstable_reach", f"invalid Muskingum parameters for {rid}")
        if float(dt) + 1e-12 < 2.0 * float(k) * float(x) or float(dt) > 2.0 * float(k) * (1.0 - float(x)) + 1e-12:
            return fail("unstable_reach", f"stability range violated for {rid}")
        denominator = float(k) - float(k) * float(x) + 0.5 * float(dt)
        if denominator <= 0:
            return fail("unstable_reach", f"nonpositive denominator for {rid}")
        c0 = (-float(k) * float(x) + 0.5 * float(dt)) / denominator
        c1 = (float(k) * float(x) + 0.5 * float(dt)) / denominator
        c2 = (float(k) - float(k) * float(x) - 0.5 * float(dt)) / denominator
        initial = item.get("initial_outflow")
        if initial is not None and not is_number(initial):
            return fail("bad_schema", f"initial_outflow for {rid} must be numeric")
        reach = {"id": rid, "from": item["from"], "to": item["to"], "C0": c0, "C1": c1, "C2": c2, "initial_outflow": None if initial is None else float(initial)}
        reaches.append(reach)
        outgoing[item["from"]].append(reach)
        indegree[item["to"]] += 1
        coefficients[rid] = {"C0": round6(c0), "C1": round6(c1), "C2": round6(c2)}

    queue = deque([node for node in nodes if indegree[node] == 0])
    topo_nodes: list[str] = []
    while queue:
        node = queue.popleft()
        topo_nodes.append(node)
        for reach_item in outgoing[node]:
            downstream = reach_item["to"]
            indegree[downstream] -= 1
            if indegree[downstream] == 0:
                queue.append(downstream)
    if len(topo_nodes) != len(nodes):
        return fail("cycle_detected", "reach network contains a cycle")

    ordered_reaches: list[dict[str, Any]] = []
    for node in topo_nodes:
        ordered_reaches.extend(outgoing[node])

    hydrographs: dict[str, list[float]] = {node: [] for node in nodes}
    reach_flows: dict[str, list[float]] = {reach["id"]: [] for reach in reaches}
    previous_input = {reach["id"]: 0.0 for reach in reaches}
    previous_output = {reach["id"]: 0.0 for reach in reaches}

    for t in range(timesteps):
        node_flow = {node: external[node][t] for node in nodes}
        current_input: dict[str, float] = {}
        current_output: dict[str, float] = {}
        for reach in ordered_reaches:
            rid = reach["id"]
            input_flow = node_flow[reach["from"]]
            if t == 0:
                output_flow = reach["initial_outflow"] if reach["initial_outflow"] is not None else input_flow
            else:
                output_flow = reach["C0"] * input_flow + reach["C1"] * previous_input[rid] + reach["C2"] * previous_output[rid]
            node_flow[reach["to"]] += output_flow
            reach_flows[rid].append(output_flow)
            current_input[rid] = input_flow
            current_output[rid] = output_flow
        for node in nodes:
            hydrographs[node].append(node_flow[node])
        previous_input = current_input
        previous_output = current_output

    rounded_hydrographs = {node: [round6(value) for value in hydrographs[node]] for node in nodes}
    rounded_reaches = {reach["id"]: [round6(value) for value in reach_flows[reach["id"]]] for reach in reaches}
    peaks = [peak_record("node", node, hydrographs[node]) for node in nodes]
    peaks.extend(peak_record("reach", reach["id"], reach_flows[reach["id"]]) for reach in reaches)
    terminal_nodes = [node for node in nodes if not outgoing[node]]
    return {
        "ok": True,
        "errors": [],
        "hydrographs": rounded_hydrographs,
        "reach_flows": rounded_reaches,
        "coefficients": coefficients,
        "peaks": peaks,
        "terminal_nodes": terminal_nodes,
    }


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv if argv is None else argv)
    if len(args) != 3:
        print("usage: python -m floodroute.simulate INPUT.json OUTPUT.json", file=sys.stderr)
        return 2
    try:
        with open(args[1], "r", encoding="utf-8") as handle:
            data = json.load(handle)
        result = solve(data)
    except Exception as exc:
        result = fail("bad_schema", str(exc))
    with open(args[2], "w", encoding="utf-8") as handle:
        json.dump(result, handle, sort_keys=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
PY
