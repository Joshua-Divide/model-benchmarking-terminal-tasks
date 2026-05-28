#!/usr/bin/env bash
# harbor-task ttl-cache-eviction-simulator
set -euo pipefail

script_dir="$(cd "$(dirname "$0")" && pwd)"
task_root=""
for candidate in "$PWD" "$script_dir/.." "/workspace" "/app" "/task"; do
  if [ -f "$candidate/ttlcache/simulate.py" ]; then
    task_root="$(cd "$candidate" && pwd)"
    break
  fi
done
if [ -z "$task_root" ]; then
  echo "could not locate task root containing ttlcache/simulate.py" >&2
  exit 1
fi

cd "$task_root"
cat > ttlcache/simulate.py <<'PYCODE'
from __future__ import annotations

import json
import sys
from typing import Any


def simulate(payload: dict[str, Any]) -> dict[str, Any]:
    cache_conf = payload.get("cache", {}) or {}
    hard = int(cache_conf.get("hard_limit_bytes", 0))
    soft = int(cache_conf.get("soft_limit_bytes", hard))
    events = payload.get("events", []) or []

    # entries: key -> {"size", "expires_at", "last_access"}
    entries: dict[str, dict[str, Any]] = {}

    operations: list[dict[str, Any]] = []
    errors: list[str] = []
    hits = 0
    misses = 0
    evictions = 0
    expirations = 0

    def total_bytes() -> int:
        return sum(e["size"] for e in entries.values())

    def sweep_expired(now: int) -> list[str]:
        nonlocal expirations
        expired_keys = []
        for k, e in list(entries.items()):
            exp = e["expires_at"]
            if exp is not None and exp <= now:
                expired_keys.append(k)
        expired_keys.sort()
        for k in expired_keys:
            del entries[k]
            expirations += 1
        return expired_keys

    for ev in events:
        op = ev.get("op")
        at = int(ev.get("at", 0))
        expired_now = sweep_expired(at)

        if op == "put":
            key = ev["key"]
            size = int(ev["size"])
            ttl = int(ev.get("ttl_ms", 0))
            evicted_keys: list[str] = []
            if size > hard:
                errors.append("oversized")
                operations.append({
                    "op": "put",
                    "key": key,
                    "at": at,
                    "status": "rejected",
                    "evicted": evicted_keys,
                    "expired": expired_now,
                })
                continue
            expires_at = None if ttl == 0 else at + ttl
            entries[key] = {
                "size": size,
                "expires_at": expires_at,
                "last_access": at,
            }
            if total_bytes() > hard:
                # Evict LRU (excluding the just-inserted key) until <= soft.
                while total_bytes() > soft:
                    candidates = [(k, v["last_access"]) for k, v in entries.items() if k != key]
                    if not candidates:
                        break
                    candidates.sort(key=lambda x: (x[1], x[0]))
                    victim = candidates[0][0]
                    del entries[victim]
                    evicted_keys.append(victim)
                    evictions += 1
            operations.append({
                "op": "put",
                "key": key,
                "at": at,
                "status": "ok",
                "evicted": evicted_keys,
                "expired": expired_now,
            })
        elif op == "get":
            key = ev["key"]
            if key in entries:
                entries[key]["last_access"] = at
                hits += 1
                operations.append({
                    "op": "get",
                    "key": key,
                    "at": at,
                    "status": "hit",
                    "expired": expired_now,
                })
            else:
                misses += 1
                operations.append({
                    "op": "get",
                    "key": key,
                    "at": at,
                    "status": "miss",
                    "expired": expired_now,
                })
        elif op == "delete":
            key = ev["key"]
            if key in entries:
                del entries[key]
                status = "ok"
            else:
                status = "missing"
            operations.append({
                "op": "delete",
                "key": key,
                "at": at,
                "status": status,
                "expired": expired_now,
            })
        elif op == "tick":
            operations.append({
                "op": "tick",
                "at": at,
                "status": "ok",
                "expired": expired_now,
            })
        else:
            errors.append(f"unknown_op:{op}")
            operations.append({
                "op": op,
                "at": at,
                "status": "error",
                "expired": expired_now,
            })

    final_entries = []
    for k in sorted(entries.keys()):
        e = entries[k]
        final_entries.append({
            "key": k,
            "size": e["size"],
            "expires_at": e["expires_at"],
            "last_access": e["last_access"],
        })

    return {
        "operations": operations,
        "final_state": {"entries": final_entries, "total_bytes": total_bytes()},
        "stats": {"hits": hits, "misses": misses, "evictions": evictions, "expirations": expirations},
        "errors": errors,
        "valid": len(errors) == 0,
    }


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 2:
        print("usage: python -m ttlcache.simulate INPUT.json OUTPUT.json", file=sys.stderr)
        return 2
    try:
        with open(args[0], encoding="utf-8") as h:
            payload = json.load(h)
        out = simulate(payload)
    except (ValueError, KeyError, TypeError) as exc:
        print(f"simulate error: {exc}", file=sys.stderr)
        return 2
    with open(args[1], "w", encoding="utf-8") as h:
        json.dump(out, h, indent=2, sort_keys=True)
        h.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
PYCODE
