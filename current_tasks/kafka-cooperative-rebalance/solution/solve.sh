#!/usr/bin/env bash
# harbor-task kafka-cooperative-rebalance
set -euo pipefail

script_dir="$(cd "$(dirname "$0")" && pwd)"
task_root=""
for candidate in "$PWD" "$script_dir/.." "/workspace" "/app" "/task"; do
  if [ -f "$candidate/kafkarebal/plan.py" ]; then
    task_root="$(cd "$candidate" && pwd)"
    break
  fi
done
if [ -z "$task_root" ]; then
  echo "could not locate task root containing kafkarebal/plan.py" >&2
  exit 1
fi

cd "$task_root"
cat > kafkarebal/plan.py <<'PYCODE'
from __future__ import annotations

import json
import sys
from typing import Any


def plan(payload: dict[str, Any]) -> dict[str, Any]:
    topics = {t["name"]: int(t["partitions"]) for t in payload.get("topics", []) or []}
    consumers_in = payload.get("consumers", []) or []
    generation = int(payload["generation"])
    protocol = payload.get("protocol", "cooperative-sticky")

    errors: list[dict[str, Any]] = []
    if protocol not in ("cooperative-sticky", "eager"):
        errors.append({"kind": "unknown_protocol", "detail": str(protocol)})

    seen: set[str] = set()
    consumers: list[dict[str, Any]] = []
    dropped_ids: set[str] = set()
    for c in consumers_in:
        cid = c["id"]
        if cid in seen:
            errors.append({"kind": "duplicate_consumer_id", "detail": cid})
            dropped_ids.add(cid)
        seen.add(cid)
    for c in consumers_in:
        if c["id"] in dropped_ids:
            continue
        subs = []
        for t in c.get("subscribed", []) or []:
            if t not in topics:
                errors.append({"kind": "unknown_topic", "detail": f"{c['id']}:{t}"})
                continue
            subs.append(t)
        consumers.append({"id": c["id"], "subscribed": subs, "owned": list(c.get("owned", []) or [])})

    # detect partition_owned_twice
    owner_count: dict[tuple[str, int], list[str]] = {}
    for c in consumers:
        for o in c["owned"]:
            key = (o["topic"], int(o["partition"]))
            owner_count.setdefault(key, []).append(c["id"])
    bad_tps: set[tuple[str, int]] = set()
    for key, owners in owner_count.items():
        if len(owners) > 1:
            errors.append({"kind": "partition_owned_twice", "detail": f"{key[0]}:{key[1]} by {sorted(owners)}"})
            bad_tps.add(key)
    # Treat bad TPs as if no one owned them
    for c in consumers:
        c["owned"] = [o for o in c["owned"] if (o["topic"], int(o["partition"])) not in bad_tps]

    # Build target assignment: per topic, distribute partitions to subscribers
    targets: dict[tuple[str, int], str] = {}
    unassigned: list[tuple[str, int]] = []
    consumers_sorted = sorted(consumers, key=lambda c: c["id"])
    for topic, n_partitions in topics.items():
        subs = [c["id"] for c in consumers_sorted if topic in c["subscribed"]]
        if not subs:
            for p in range(n_partitions):
                unassigned.append((topic, p))
            continue
        n_subs = len(subs)
        base = n_partitions // n_subs
        leftover = n_partitions % n_subs
        counts = {cid: base + (1 if i < leftover else 0) for i, cid in enumerate(subs)}
        # Assign partitions 0..n-1 round-robin honoring counts (id-ascending)
        idx = 0
        for cid in subs:
            for _ in range(counts[cid]):
                targets[(topic, idx)] = cid
                idx += 1

    # For each consumer, classify owned partitions into retain vs revoke
    cid_to_consumer = {c["id"]: c for c in consumers}
    retained: dict[str, list[tuple[str, int]]] = {c["id"]: [] for c in consumers}
    revoked: dict[str, list[tuple[str, int]]] = {c["id"]: [] for c in consumers}
    for c in consumers:
        for o in c["owned"]:
            key = (o["topic"], int(o["partition"]))
            tgt = targets.get(key)
            if tgt == c["id"]:
                retained[c["id"]].append(key)
            else:
                revoked[c["id"]].append(key)

    # Build next_owned and pending_assignment depending on protocol
    assignments_out = []
    pending_assignment: list[tuple[str, int, str]] = []

    if protocol == "eager":
        # revoke everything currently owned, assign fresh
        for c in consumers_sorted:
            owned_keys = [(o["topic"], int(o["partition"])) for o in c["owned"]]
            new_owned = [k for k, v in targets.items() if v == c["id"]]
            new_owned.sort()
            owned_keys.sort()
            assignments_out.append({
                "consumer": c["id"],
                "next_owned": [{"topic": t, "partition": p} for (t, p) in new_owned],
                "revoked": [{"topic": t, "partition": p} for (t, p) in owned_keys],
            })
    else:
        for c in consumers_sorted:
            keep = sorted(retained[c["id"]])
            rev = sorted(revoked[c["id"]])
            assignments_out.append({
                "consumer": c["id"],
                "next_owned": [{"topic": t, "partition": p} for (t, p) in keep],
                "revoked": [{"topic": t, "partition": p} for (t, p) in rev],
            })
        # pending = partitions in targets not in any consumer's retained
        retained_all = {k for keep in retained.values() for k in keep}
        for key in sorted(targets.keys()):
            if key in retained_all:
                continue
            pending_assignment.append((key[0], key[1], targets[key]))

    unassigned.sort()
    return {
        "generation": generation + 1,
        "protocol": protocol,
        "assignments": assignments_out,
        "pending_assignment": [{"topic": t, "partition": p, "target_consumer": c} for (t, p, c) in pending_assignment],
        "unassigned": [{"topic": t, "partition": p} for (t, p) in unassigned],
        "errors": errors,
        "valid": not errors,
    }


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 2:
        print("usage: python -m kafkarebal.plan INPUT.json OUTPUT.json", file=sys.stderr)
        return 2
    try:
        with open(args[0], encoding="utf-8") as h:
            payload = json.load(h)
        out = plan(payload)
    except (ValueError, KeyError, TypeError) as exc:
        print(f"plan error: {exc}", file=sys.stderr)
        return 2
    with open(args[1], "w", encoding="utf-8") as h:
        json.dump(out, h, indent=2, sort_keys=True)
        h.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
PYCODE
