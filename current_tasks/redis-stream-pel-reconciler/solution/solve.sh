#!/usr/bin/env bash
# harbor-task redis-stream-pel-reconciler
set -euo pipefail

script_dir="$(cd "$(dirname "$0")" && pwd)"
task_root=""
for candidate in "$PWD" "$script_dir/.." "/workspace" "/app" "/task"; do
  if [ -f "$candidate/redispel/replay.py" ]; then
    task_root="$(cd "$candidate" && pwd)"
    break
  fi
done
if [ -z "$task_root" ]; then
  echo "could not locate task root containing redispel/replay.py" >&2
  exit 1
fi

cd "$task_root"
cat > redispel/replay.py <<'PYCODE'
from __future__ import annotations

import json
import sys
from typing import Any


def parse_id(s: str) -> tuple[int, int]:
    parts = s.split("-", 1)
    return (int(parts[0]), int(parts[1]) if len(parts) > 1 else 0)


def replay(payload: dict[str, Any]) -> dict[str, Any]:
    groups = payload.get("groups", []) or []
    events = payload.get("events", []) or []

    stream: set[str] = set()
    pel: dict[str, dict[str, dict[str, Any]]] = {g: {} for g in groups}
    errors: list[dict[str, Any]] = []

    def err(idx: int, kind: str, detail: str) -> None:
        errors.append({"op_index": idx, "kind": kind, "detail": detail})

    for i, ev in enumerate(events):
        op = ev["op"]
        if op == "XADD":
            stream.add(ev["id"])
        elif op == "XREADGROUP":
            g = ev["group"]
            if g not in pel:
                err(i, "unknown_group", g)
                continue
            consumer = ev["consumer"]
            at = int(ev.get("at", 0))
            for sid in ev["ids"]:
                if sid not in stream:
                    err(i, "unknown_id", sid)
                    continue
                if sid in pel[g]:
                    entry = pel[g][sid]
                    if entry["consumer"] != consumer:
                        err(i, "entry_already_owned", f"{sid} owned by {entry['consumer']}")
                        continue
                    entry["delivery_count"] += 1
                    entry["last_delivered_ms"] = at
                else:
                    pel[g][sid] = {"consumer": consumer, "delivery_count": 1, "last_delivered_ms": at}
        elif op == "XACK":
            g = ev["group"]
            if g not in pel:
                err(i, "unknown_group", g)
                continue
            for sid in ev["ids"]:
                if sid not in pel[g]:
                    err(i, "ack_not_pending", sid)
                    continue
                del pel[g][sid]
        elif op == "XCLAIM":
            g = ev["group"]
            if g not in pel:
                err(i, "unknown_group", g)
                continue
            consumer = ev["consumer"]
            min_idle = int(ev["min_idle_ms"])
            at = int(ev["at"])
            for sid in ev["ids"]:
                if sid not in pel[g]:
                    err(i, "claim_not_pending", sid)
                    continue
                entry = pel[g][sid]
                idle = at - entry["last_delivered_ms"]
                if idle < min_idle:
                    err(i, "claim_min_idle_unmet", f"idle={idle}<{min_idle}")
                    continue
                entry["consumer"] = consumer
                entry["delivery_count"] += 1
                entry["last_delivered_ms"] = at
        elif op == "XAUTOCLAIM":
            g = ev["group"]
            if g not in pel:
                err(i, "unknown_group", g)
                continue
            consumer = ev["consumer"]
            min_idle = int(ev["min_idle_ms"])
            at = int(ev["at"])
            count = int(ev.get("count", 10))
            ordered_ids = sorted(pel[g].keys(), key=parse_id)
            claimed = 0
            for sid in ordered_ids:
                if claimed >= count:
                    break
                entry = pel[g][sid]
                idle = at - entry["last_delivered_ms"]
                if idle >= min_idle:
                    entry["consumer"] = consumer
                    entry["delivery_count"] += 1
                    entry["last_delivered_ms"] = at
                    claimed += 1
        else:
            err(i, "unknown_op", op)

    stream_ids = sorted(stream, key=parse_id)
    pending_per_group: dict[str, list[dict[str, Any]]] = {}
    for g, entries in pel.items():
        rows = []
        for sid in sorted(entries.keys(), key=parse_id):
            row = {"id": sid}
            row.update(entries[sid])
            rows.append(row)
        pending_per_group[g] = rows

    return {
        "stream_ids": stream_ids,
        "pending_per_group": pending_per_group,
        "errors": errors,
        "valid": not errors,
    }


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 2:
        print("usage: python -m redispel.replay INPUT.json OUTPUT.json", file=sys.stderr)
        return 2
    try:
        with open(args[0], encoding="utf-8") as h:
            payload = json.load(h)
        out = replay(payload)
    except (ValueError, KeyError, TypeError) as exc:
        print(f"replay error: {exc}", file=sys.stderr)
        return 2
    with open(args[1], "w", encoding="utf-8") as h:
        json.dump(out, h, indent=2, sort_keys=True)
        h.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
PYCODE
