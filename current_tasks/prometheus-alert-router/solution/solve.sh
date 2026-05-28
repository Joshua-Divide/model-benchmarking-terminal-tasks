#!/usr/bin/env bash
# harbor-task prometheus-alert-router
set -euo pipefail

script_dir="$(cd "$(dirname "$0")" && pwd)"
task_root=""
for candidate in "$PWD" "$script_dir/.." "/workspace" "/app" "/task"; do
  if [ -f "$candidate/alertroute/router.py" ]; then
    task_root="$(cd "$candidate" && pwd)"
    break
  fi
done
if [ -z "$task_root" ]; then
  echo "could not locate task root containing alertroute/router.py" >&2
  exit 1
fi

cd "$task_root"
cat > alertroute/router.py <<'PYCODE'
from __future__ import annotations

import json
import sys
from typing import Any


def matches(node_matchers: dict[str, str], labels: dict[str, str]) -> bool:
    for k, v in node_matchers.items():
        if labels.get(k) != v:
            return False
    return True


def route_one(node: dict[str, Any], labels: dict[str, str], parent_gb: list[str]) -> list[tuple[str, list[str]]]:
    eff_gb = node.get("group_by")
    if eff_gb is None:
        eff_gb = parent_gb
    results: list[tuple[str, list[str]]] = []
    matched_any = False
    for child in node.get("routes", []) or []:
        if matches(child.get("matchers", {}) or {}, labels):
            matched_any = True
            results.extend(route_one(child, labels, list(eff_gb)))
            if not child.get("continue", False):
                break
    if not matched_any:
        results.append((node["receiver"], list(eff_gb)))
    return results


def routing(payload: dict[str, Any]) -> dict[str, Any]:
    tree = payload["tree"]
    alerts = payload.get("alerts", []) or []
    inhibit_rules = payload.get("inhibit_rules", []) or []
    errors: list[dict[str, Any]] = []

    # Per-alert: list of (receiver, group_by, group_key)
    assignments: list[tuple[str, str, list[str], dict[str, Any]]] = []

    for a in alerts:
        labels = a["labels"]
        rec_gbs = route_one(tree, labels, list(tree.get("group_by", []) or []))
        for receiver, gb in rec_gbs:
            key_parts: list[str] = []
            for lab in gb:
                if lab in labels:
                    key_parts.append(f"{lab}={labels[lab]}")
                else:
                    key_parts.append(f"{lab}=<missing>")
                    errors.append({"kind": "unknown_label_in_group_by", "detail": f"{a['id']}:{lab}"})
            group_key = "|".join(key_parts)
            assignments.append((receiver, group_key, list(gb), a))

    # Inhibition
    inhibited_set: set[str] = set()
    for rule in inhibit_rules:
        src_m = rule.get("source_matchers", {}) or {}
        tgt_m = rule.get("target_matchers", {}) or {}
        equal = rule.get("equal", []) or []
        sources = [a for a in alerts if matches(src_m, a["labels"])]
        targets = [a for a in alerts if matches(tgt_m, a["labels"])]
        for t in targets:
            for s in sources:
                if s["id"] == t["id"]:
                    continue
                if all(lab in t["labels"] and lab in s["labels"] and t["labels"][lab] == s["labels"][lab] for lab in equal):
                    inhibited_set.add(t["id"])
                    break

    inhibited = [a["id"] for a in alerts if a["id"] in inhibited_set]

    # Group assignments (filter inhibited)
    groups: dict[tuple[str, str, tuple[str, ...]], list[str]] = {}
    for receiver, group_key, gb, a in assignments:
        if a["id"] in inhibited_set:
            continue
        k = (receiver, group_key, tuple(gb))
        groups.setdefault(k, []).append(a["id"])

    routed = []
    for (receiver, group_key, gb), ids in sorted(groups.items()):
        routed.append({
            "receiver": receiver,
            "group_key": group_key,
            "group_by": list(gb),
            "alerts": sorted(ids),
        })

    # Dedupe errors
    seen: set[tuple[str, str]] = set()
    deduped_errors = []
    for e in errors:
        key = (e["kind"], e["detail"])
        if key not in seen:
            seen.add(key)
            deduped_errors.append(e)

    return {
        "routed": routed,
        "inhibited": inhibited,
        "errors": deduped_errors,
        "valid": not deduped_errors,
    }


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 2:
        print("usage: python -m alertroute.router INPUT.json OUTPUT.json", file=sys.stderr)
        return 2
    try:
        with open(args[0], encoding="utf-8") as h:
            payload = json.load(h)
        out = routing(payload)
    except (ValueError, KeyError, TypeError) as exc:
        print(f"router error: {exc}", file=sys.stderr)
        return 2
    with open(args[1], "w", encoding="utf-8") as h:
        json.dump(out, h, indent=2, sort_keys=True)
        h.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
PYCODE
