#!/usr/bin/env bash
# harbor-task warehouse-wave-picker
set -euo pipefail
script_dir="$(cd "$(dirname "$0")" && pwd)"
task_root=""
for candidate in "$PWD" "$script_dir/.." "/workspace" "/app" "/task"; do
  if [ -f "$candidate/wavepicker/pick.py" ]; then task_root="$(cd "$candidate" && pwd)"; break; fi
done
if [ -z "$task_root" ]; then echo "could not locate task root containing wavepicker/pick.py" >&2; exit 1; fi
cd "$task_root"
cat > wavepicker/pick.py <<'PYCODE'
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from typing import Any


def parse_time(text: str) -> datetime:
    if not isinstance(text, str) or not text.endswith("Z"):
        raise ValueError("bad timestamp")
    return datetime.fromisoformat(text[:-1] + "+00:00").astimezone(timezone.utc)


def score_order(order: dict[str, Any], now: datetime) -> int:
    minutes = int((order["deadline_dt"] - now).total_seconds() // 60)
    urgency = max(0, 480 - minutes)
    return int(order["priority"]) * 1000 + urgency + order["units"]


def prepare(payload: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]], datetime]:
    now = parse_time(payload["now"])
    pickers = []
    seen = set()
    for p in payload.get("pickers", []):
        pid = p["id"]
        if pid in seen:
            raise ValueError("duplicate picker")
        seen.add(pid)
        pickers.append({"id": pid, "zones": set(p.get("zones", [])), "capacity_units": int(p["capacity_units"]), "max_lines": int(p["max_lines"])})
    orders = []
    seen = set()
    for o in payload.get("orders", []):
        oid = o["id"]
        if oid in seen:
            raise ValueError("duplicate order")
        seen.add(oid)
        lines = o.get("lines", [])
        units = 0
        zones = set()
        for row in lines:
            qty = int(row["qty"])
            if qty <= 0:
                raise ValueError("qty must be positive")
            units += qty
            zones.add(row["zone"])
        order = {"id": oid, "priority": int(o.get("priority", 0)), "deadline_dt": parse_time(o["deadline"]), "units": units, "lines": len(lines), "zones": zones}
        order["score"] = score_order(order, now)
        orders.append(order)
    orders.sort(key=lambda o: o["id"])
    pickers.sort(key=lambda p: p["id"])
    return orders, pickers, now


def feasible(order: dict[str, Any], picker: dict[str, Any]) -> bool:
    return order["zones"].issubset(picker["zones"]) and order["units"] <= picker["capacity_units"] and order["lines"] <= picker["max_lines"]


def choose(orders: list[dict[str, Any]], pickers: list[dict[str, Any]]) -> dict[str, list[str]]:
    by_id = {o["id"]: o for o in orders}
    state = {p["id"]: {"units": 0, "lines": 0, "orders": []} for p in pickers}
    best_key: tuple[Any, ...] | None = None
    best_assign: dict[str, list[str]] = {p["id"]: [] for p in pickers}
    current: dict[str, str] = {}

    def key_for() -> tuple[Any, ...]:
        ids = sorted(current)
        total_score = sum(by_id[oid]["score"] for oid in ids)
        total_units = sum(by_id[oid]["units"] for oid in ids)
        return (total_score, len(ids), -total_units, tuple(chr(255) for _ in ids) if not ids else tuple(chr(255 - 0) for _ in []), tuple(reversed([chr(255) + oid for oid in ids])))

    def better_key() -> tuple[Any, ...]:
        ids = sorted(current)
        total_score = sum(by_id[oid]["score"] for oid in ids)
        total_units = sum(by_id[oid]["units"] for oid in ids)
        inv = tuple(tuple(-ord(ch) for ch in oid) for oid in ids)
        return (total_score, len(ids), -total_units, inv)

    def snapshot() -> dict[str, list[str]]:
        out = {p["id"]: [] for p in pickers}
        for oid, pid in current.items():
            out[pid].append(oid)
        return {pid: sorted(ids) for pid, ids in out.items()}

    def search(idx: int) -> None:
        nonlocal best_key, best_assign
        if idx == len(orders):
            k = better_key()
            if best_key is None or k > best_key:
                best_key = k
                best_assign = snapshot()
            return
        order = orders[idx]
        for picker in pickers:
            sid = picker["id"]
            slot = state[sid]
            if order["zones"].issubset(picker["zones"]) and slot["units"] + order["units"] <= picker["capacity_units"] and slot["lines"] + order["lines"] <= picker["max_lines"]:
                slot["units"] += order["units"]; slot["lines"] += order["lines"]; current[order["id"]] = sid
                search(idx + 1)
                current.pop(order["id"]); slot["units"] -= order["units"]; slot["lines"] -= order["lines"]
        search(idx + 1)

    search(0)
    return best_assign


def reason(order: dict[str, Any], pickers: list[dict[str, Any]]) -> str:
    supporting = [p for p in pickers if order["zones"].issubset(p["zones"])]
    if not supporting:
        return "unsupported_zone"
    if not any(order["units"] <= p["capacity_units"] and order["lines"] <= p["max_lines"] for p in supporting):
        return "too_large"
    return "not_selected"


def pick(payload: dict[str, Any]) -> dict[str, Any]:
    orders, pickers, _now = prepare(payload)
    by_id = {o["id"]: o for o in orders}
    assignment = choose(orders, pickers)
    waves = []
    assigned = set()
    for picker in pickers:
        ids = assignment.get(picker["id"], [])
        if not ids:
            continue
        assigned.update(ids)
        units = sum(by_id[oid]["units"] for oid in ids)
        lines = sum(by_id[oid]["lines"] for oid in ids)
        zones = sorted({z for oid in ids for z in by_id[oid]["zones"]})
        score = sum(by_id[oid]["score"] for oid in ids)
        waves.append({"picker": picker["id"], "orders": ids, "units": units, "lines": lines, "zones": zones, "score": score})
    waves.sort(key=lambda w: w["picker"])
    unassigned = [{"order": o["id"], "reason": reason(o, pickers)} for o in orders if o["id"] not in assigned]
    return {"waves": waves, "unassigned": unassigned, "summary": {"assigned_orders": len(assigned), "unassigned_orders": len(unassigned), "wave_count": len(waves), "total_score": sum(w["score"] for w in waves)}}


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 2:
        return 2
    try:
        with open(args[0], encoding="utf-8") as handle:
            payload = json.load(handle)
        if not isinstance(payload, dict):
            raise ValueError("payload must be object")
        report = pick(payload)
    except Exception:
        return 2
    with open(args[1], "w", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2, sort_keys=True)
        handle.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
PYCODE
