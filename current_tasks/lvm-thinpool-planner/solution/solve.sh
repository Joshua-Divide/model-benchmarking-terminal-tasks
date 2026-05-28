#!/usr/bin/env bash
# harbor-task lvm-thinpool-planner
set -euo pipefail

script_dir="$(cd "$(dirname "$0")" && pwd)"
task_root=""
for candidate in "$PWD" "$script_dir/.." "/workspace" "/app" "/task"; do
  if [ -f "$candidate/lvmpool/planner.py" ]; then
    task_root="$(cd "$candidate" && pwd)"
    break
  fi
done
if [ -z "$task_root" ]; then
  echo "could not locate task root containing lvmpool/planner.py" >&2
  exit 1
fi

cd "$task_root"
cat > lvmpool/planner.py <<'PYCODE'
from __future__ import annotations

import json
import sys
from typing import Any


def plan(payload: dict[str, Any]) -> dict[str, Any]:
    pool = payload["pool"]
    pool_size = int(pool["size_pe"])
    meta_size = int(pool["metadata_size_pe"])
    policy = payload.get("policy", {}) or {}
    overcommit = policy.get("overcommit", "block")
    min_free_meta = int(policy.get("min_free_metadata_pe", 0))
    volumes_in = payload.get("volumes", []) or []
    operations = payload.get("operations", []) or []

    vols: dict[str, dict[str, Any]] = {}
    for v in volumes_in:
        vols[v["name"]] = {
            "name": v["name"],
            "provisioned_pe": int(v["provisioned_pe"]),
            "allocated_pe": int(v.get("allocated_pe", 0)),
            "snapshot_of": v.get("snapshot_of"),
        }

    errors: list[dict[str, Any]] = []
    applied: list[dict[str, Any]] = []

    def pool_provisioned() -> int:
        return sum(v["provisioned_pe"] for v in vols.values() if v["snapshot_of"] is None)

    def pool_allocated() -> int:
        return sum(v["allocated_pe"] for v in vols.values())

    def free_metadata() -> int:
        used = len(vols)  # each vol = 1 metadata extent
        return meta_size - used

    for idx, op in enumerate(operations):
        kind = op["op"]
        ok = True
        if kind == "create":
            name = op["name"]
            prov = int(op["provisioned_pe"])
            if name in vols:
                errors.append({"op_index": idx, "kind": "duplicate_volume_name", "detail": name})
                ok = False
            elif free_metadata() - 1 < min_free_meta:
                errors.append({"op_index": idx, "kind": "metadata_exhausted", "detail": f"would leave {free_metadata()-1} free"})
                ok = False
            else:
                new_total = pool_provisioned() + prov
                if new_total > pool_size and overcommit == "block":
                    errors.append({"op_index": idx, "kind": "overcommit_blocked", "detail": f"{new_total}>{pool_size}"})
                    ok = False
                elif new_total > pool_size and overcommit == "warn":
                    errors.append({"op_index": idx, "kind": "overcommit_warning", "detail": f"{new_total}>{pool_size}"})
            if ok:
                vols[name] = {"name": name, "provisioned_pe": prov, "allocated_pe": 0, "snapshot_of": None}
        elif kind == "snapshot":
            name = op["name"]
            source = op["source"]
            if name in vols:
                errors.append({"op_index": idx, "kind": "duplicate_volume_name", "detail": name})
                ok = False
            elif source not in vols:
                errors.append({"op_index": idx, "kind": "snapshot_source_missing", "detail": source})
                ok = False
            elif vols[source]["snapshot_of"] is not None:
                errors.append({"op_index": idx, "kind": "snapshot_of_snapshot", "detail": source})
                ok = False
            elif free_metadata() - 1 < min_free_meta:
                errors.append({"op_index": idx, "kind": "metadata_exhausted", "detail": "snapshot would exhaust"})
                ok = False
            if ok:
                vols[name] = {
                    "name": name,
                    "provisioned_pe": vols[source]["provisioned_pe"],
                    "allocated_pe": 0,
                    "snapshot_of": source,
                }
        elif kind == "write":
            name = op["name"]
            add = int(op["additional_pe"])
            if name not in vols:
                errors.append({"op_index": idx, "kind": "volume_not_found", "detail": name})
                ok = False
            else:
                v = vols[name]
                new_alloc = min(v["allocated_pe"] + add, v["provisioned_pe"])
                delta = new_alloc - v["allocated_pe"]
                new_pool_alloc = pool_allocated() + delta
                if new_pool_alloc > pool_size:
                    errors.append({"op_index": idx, "kind": "allocated_exceeds_pool", "detail": f"{new_pool_alloc}>{pool_size}"})
                    ok = False
                else:
                    v["allocated_pe"] = new_alloc
        elif kind == "delete":
            name = op["name"]
            if name not in vols:
                errors.append({"op_index": idx, "kind": "volume_not_found", "detail": name})
                ok = False
            else:
                dependents = [n for n, v in vols.items() if v["snapshot_of"] == name]
                if dependents:
                    errors.append({"op_index": idx, "kind": "snapshot_dependency", "detail": f"{name} has snapshots {sorted(dependents)}"})
                    ok = False
                else:
                    del vols[name]
        else:
            errors.append({"op_index": idx, "kind": "unknown_op", "detail": kind})
            ok = False
        applied.append({"op": kind, "name": op.get("name") or op.get("source", ""), "status": "ok" if ok else "blocked"})

    final_vols = sorted(vols.values(), key=lambda v: v["name"])
    prov_total = sum(v["provisioned_pe"] for v in final_vols if v["snapshot_of"] is None)
    alloc_total = sum(v["allocated_pe"] for v in final_vols)
    overcommit_pe = max(0, prov_total - pool_size)

    any_blocked = any(a["status"] == "blocked" for a in applied)
    valid = not any_blocked

    return {
        "applied": applied,
        "final_state": {
            "volumes": final_vols,
            "pool_provisioned_pe": prov_total,
            "pool_allocated_pe": alloc_total,
            "overcommit_pe": overcommit_pe,
        },
        "errors": errors,
        "valid": valid,
    }


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 2:
        print("usage: python -m lvmpool.planner INPUT.json OUTPUT.json", file=sys.stderr)
        return 2
    try:
        with open(args[0], encoding="utf-8") as h:
            payload = json.load(h)
        out = plan(payload)
    except (ValueError, KeyError, TypeError) as exc:
        print(f"planner error: {exc}", file=sys.stderr)
        return 2
    with open(args[1], "w", encoding="utf-8") as h:
        json.dump(out, h, indent=2, sort_keys=True)
        h.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
PYCODE
