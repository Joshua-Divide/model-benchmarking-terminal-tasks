# harbor-task stp-bridge-converger
#!/usr/bin/env bash
set -euo pipefail

script_dir="$(cd "$(dirname "$0")" && pwd)"
task_root=""
for candidate in "$PWD" "$script_dir/.." "/workspace" "/app" "/task"; do
  if [ -f "$candidate/stpconverge/converge.py" ]; then
    task_root="$(cd "$candidate" && pwd)"
    break
  fi
done
if [ -z "$task_root" ]; then
  echo "could not locate task root containing stpconverge/converge.py" >&2
  exit 1
fi

cd "$task_root"
cat > stpconverge/converge.py <<'PYCODE'
from __future__ import annotations

import heapq
import json
import sys
from typing import Any


def normalize_mac(value: str) -> str:
    if not isinstance(value, str):
        raise ValueError("mac must be string")
    parts = value.lower().split(":")
    if len(parts) != 6 or not all(len(p) == 2 for p in parts):
        raise ValueError(f"bad mac: {value!r}")
    int("".join(parts), 16)  # validate hex
    return ":".join(parts)


def parse(payload: dict[str, Any]):
    bridges: dict[str, dict[str, Any]] = {}
    seen_macs: set[str] = set()
    for b in payload["bridges"]:
        bid = b["id"]
        if not isinstance(bid, str):
            raise ValueError("bridge id must be string")
        if bid in bridges:
            raise ValueError(f"duplicate bridge id: {bid}")
        mac = normalize_mac(b["mac"])
        if mac in seen_macs:
            raise ValueError(f"duplicate mac: {mac}")
        seen_macs.add(mac)
        priority = int(b["priority"])
        ports: dict[int, int] = {}
        for p in b["ports"]:
            pid = int(p["port_id"])
            cost = int(p["cost"])
            if cost < 1 or cost > 200_000_000:
                raise ValueError(f"port cost out of range: {cost}")
            if pid in ports:
                raise ValueError("duplicate port id within bridge")
            ports[pid] = cost
        bridges[bid] = {
            "id": bid,
            "priority": priority,
            "mac": mac,
            "bridge_id": (priority, mac),
            "ports": ports,
        }
    links: list[tuple[tuple[str, int], tuple[str, int]]] = []
    used: set[tuple[str, int]] = set()
    for link in payload["links"]:
        a = (link["a"]["bridge_id"], int(link["a"]["port_id"]))
        b = (link["b"]["bridge_id"], int(link["b"]["port_id"]))
        if a[0] == b[0]:
            raise ValueError("self-link forbidden")
        if a[0] not in bridges or b[0] not in bridges:
            raise ValueError("unknown bridge in link")
        if a[1] not in bridges[a[0]]["ports"] or b[1] not in bridges[b[0]]["ports"]:
            raise ValueError("unknown port in link")
        if a in used or b in used:
            raise ValueError("port participates in more than one link")
        used.add(a)
        used.add(b)
        links.append((a, b))
    if bridges:
        adj: dict[str, list[str]] = {bid: [] for bid in bridges}
        for (ab, _), (bb, _) in links:
            adj[ab].append(bb)
            adj[bb].append(ab)
        seen: set[str] = set()
        stack = [next(iter(bridges))]
        while stack:
            x = stack.pop()
            if x in seen:
                continue
            seen.add(x)
            stack.extend(adj[x])
        if seen != set(bridges):
            raise ValueError("topology is not connected")
    return bridges, links


def converge(payload: dict[str, Any]) -> dict[str, Any]:
    bridges, links = parse(payload)
    if not bridges:
        return {"root_bridge_id": "", "bridges": [], "ports": []}
    root_id = min(bridges.values(), key=lambda b: b["bridge_id"])["id"]
    adj: dict[str, list[tuple[str, int, int]]] = {bid: [] for bid in bridges}
    for (ab, ap), (bb, bp) in links:
        adj[ab].append((bb, ap, bp))
        adj[bb].append((ab, bp, ap))

    cost: dict[str, int | float] = {bid: float("inf") for bid in bridges}
    cost[root_id] = 0
    heap: list[tuple[int, str]] = [(0, root_id)]
    while heap:
        c, x = heapq.heappop(heap)
        if c > cost[x]:
            continue
        for (nb, _own_port, neigh_port) in adj[x]:
            new = c + bridges[nb]["ports"][neigh_port]
            if new < cost[nb]:
                cost[nb] = new
                heapq.heappush(heap, (new, nb))

    root_port: dict[str, int | None] = {root_id: None}
    for bid in bridges:
        if bid == root_id:
            continue
        best_key = None
        best_port: int | None = None
        for (nb, own_port, neigh_port) in adj[bid]:
            advertised = cost[nb] + bridges[bid]["ports"][own_port]
            key = (advertised, bridges[nb]["bridge_id"], neigh_port, own_port)
            if best_key is None or key < best_key:
                best_key = key
                best_port = own_port
        root_port[bid] = best_port

    designated: set[tuple[str, int]] = set()
    for (a_bid, a_port), (b_bid, b_port) in links:
        a_key = (cost[a_bid], bridges[a_bid]["bridge_id"], a_port)
        b_key = (cost[b_bid], bridges[b_bid]["bridge_id"], b_port)
        if a_key <= b_key:
            designated.add((a_bid, a_port))
        else:
            designated.add((b_bid, b_port))

    linked: set[tuple[str, int]] = set()
    for (ab, ap), (bb, bp) in links:
        linked.add((ab, ap))
        linked.add((bb, bp))

    bridge_order = sorted(bridges, key=lambda x: bridges[x]["bridge_id"])
    bridges_out = []
    for bid in bridge_order:
        bridges_out.append(
            {
                "bridge_id": bid,
                "root_path_cost": int(cost[bid]),
                "root_port": root_port[bid],
            }
        )
    ports_out = []
    for bid in bridge_order:
        for pid in sorted(bridges[bid]["ports"]):
            if (bid, pid) not in linked:
                ports_out.append(
                    {"bridge_id": bid, "port_id": pid, "role": "disabled", "state": "disabled"}
                )
                continue
            if root_port.get(bid) == pid:
                ports_out.append(
                    {"bridge_id": bid, "port_id": pid, "role": "root", "state": "forwarding"}
                )
            elif (bid, pid) in designated:
                ports_out.append(
                    {"bridge_id": bid, "port_id": pid, "role": "designated", "state": "forwarding"}
                )
            else:
                ports_out.append(
                    {"bridge_id": bid, "port_id": pid, "role": "blocked", "state": "blocking"}
                )

    return {"root_bridge_id": root_id, "bridges": bridges_out, "ports": ports_out}


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 2:
        print("usage: python -m stpconverge.converge TOPOLOGY.json STATE.json", file=sys.stderr)
        return 2
    try:
        with open(args[0], encoding="utf-8") as handle:
            payload = json.load(handle)
        out = converge(payload)
    except (ValueError, KeyError, TypeError) as exc:
        print(f"converge error: {exc}", file=sys.stderr)
        return 2
    with open(args[1], "w", encoding="utf-8") as handle:
        json.dump(out, handle, indent=2, sort_keys=True)
        handle.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
PYCODE
