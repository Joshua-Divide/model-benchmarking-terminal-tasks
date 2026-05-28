#!/usr/bin/env bash
# harbor-task ospf-area-summarizer
set -euo pipefail

script_dir="$(cd "$(dirname "$0")" && pwd)"
task_root=""
for candidate in "$PWD" "$script_dir/.." "/workspace" "/app" "/task"; do
  if [ -f "$candidate/ospfsum/route.py" ]; then
    task_root="$(cd "$candidate" && pwd)"
    break
  fi
done
if [ -z "$task_root" ]; then
  echo "could not locate task root containing ospfsum/route.py" >&2
  exit 1
fi

cd "$task_root"
cat > ospfsum/route.py <<'PYCODE'
from __future__ import annotations

import ipaddress
import json
import sys
from typing import Any

TYPE_PREF = {"intra-area": 1, "summary": 2, "external": 3}


def route(payload: dict[str, Any]) -> dict[str, Any]:
    areas = payload.get("areas", []) or []
    routers = payload.get("routers", []) or []
    routes = payload.get("routes", []) or []
    summaries = payload.get("summaries", []) or []

    errors: list[dict[str, Any]] = []
    area_ids = {a["id"]: a for a in areas}
    router_ids = {r["id"]: r for r in routers}

    backbone = next((a for a in areas if a.get("is_backbone") or a["id"] == "0.0.0.0"), None)
    if backbone is None:
        errors.append({"kind": "missing_backbone", "detail": "no backbone area"})
    backbone_id = backbone["id"] if backbone else None

    # Validate non-backbone areas have at least one router connecting to backbone
    if backbone_id is not None:
        for a in areas:
            if a["id"] == backbone_id:
                continue
            has_abr = any(backbone_id in r["areas"] and a["id"] in r["areas"] for r in routers)
            if not has_abr:
                errors.append({"kind": "non_backbone_isolated", "detail": a["id"]})

    for r in routes:
        if r["area"] not in area_ids:
            errors.append({"kind": "unknown_area_in_route", "detail": r["area"]})
        if r["via_router"] not in router_ids:
            errors.append({"kind": "unknown_router_in_route", "detail": r["via_router"]})

    valid_summaries: list[dict[str, Any]] = []
    for s in summaries:
        ab = router_ids.get(s["abr"])
        if not ab or backbone_id not in (ab.get("areas") or []) or s["area"] not in (ab.get("areas") or []):
            errors.append({"kind": "summary_abr_not_in_area", "detail": f"{s['abr']}:{s['area']}"})
            continue
        valid_summaries.append(s)

    if errors:
        return {"routing_table": [], "summaries_emitted": [], "errors": errors, "valid": False}

    # Apply summaries: for each, mark covered intra-area routes as suppressed FROM SUMMARY VIEW
    # and emit a summary route into the backbone.
    summaries_emitted = []
    summary_routes = []
    for s in valid_summaries:
        # Synthesize summary route in backbone
        summary_routes.append({
            "prefix": s["prefix"],
            "via_router": s["abr"],
            "cost": s["metric"],
            "type": "summary",
        })
        summaries_emitted.append(s)

    # Now collapse all routes by prefix
    candidates: dict[str, list[dict[str, Any]]] = {}
    for r in routes:
        candidates.setdefault(r["prefix"], []).append({
            "prefix": r["prefix"],
            "via_router": r["via_router"],
            "cost": r["cost"],
            "type": r["type"],
        })
    for sr in summary_routes:
        candidates.setdefault(sr["prefix"], []).append(sr)

    def sort_key(r):
        return (TYPE_PREF.get(r["type"], 99), r["cost"], r["via_router"])

    routing_table = []
    for prefix in sorted(candidates):
        chosen = sorted(candidates[prefix], key=sort_key)[0]
        routing_table.append(chosen)

    summaries_emitted.sort(key=lambda s: (s["area"], s["prefix"]))
    return {
        "routing_table": routing_table,
        "summaries_emitted": summaries_emitted,
        "errors": errors,
        "valid": not errors,
    }


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 2:
        print("usage: python -m ospfsum.route INPUT.json OUTPUT.json", file=sys.stderr)
        return 2
    try:
        with open(args[0], encoding="utf-8") as h:
            payload = json.load(h)
        out = route(payload)
    except (ValueError, KeyError, TypeError) as exc:
        print(f"route error: {exc}", file=sys.stderr)
        return 2
    with open(args[1], "w", encoding="utf-8") as h:
        json.dump(out, h, indent=2, sort_keys=True)
        h.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
PYCODE
