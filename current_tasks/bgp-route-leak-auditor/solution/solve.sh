# harbor-task bgp-route-leak-auditor
#!/usr/bin/env bash
set -euo pipefail

script_dir="$(cd "$(dirname "$0")" && pwd)"
task_root=""
for candidate in "$PWD" "$script_dir/.." "/workspace" "/app" "/task"; do
  if [ -f "$candidate/bgpaudit/audit.py" ]; then
    task_root="$(cd "$candidate" && pwd)"
    break
  fi
done

if [ -z "$task_root" ]; then
  echo "could not locate task root containing bgpaudit/audit.py" >&2
  exit 1
fi

cd "$task_root"
cat > bgpaudit/audit.py <<'PYCODE'
from __future__ import annotations

import json
import sys
from typing import Any


VIOLATION_KINDS = ("valley", "as_loop", "bad_origin", "unknown_link")


def build_relationships(items: list[dict[str, Any]]) -> dict[tuple[str, str], str]:
    table: dict[tuple[str, str], str] = {}
    for entry in items:
        keys = set(entry)
        if keys == {"provider", "customer"}:
            provider, customer = entry["provider"], entry["customer"]
            if not (isinstance(provider, str) and isinstance(customer, str)):
                raise ValueError("AS identifiers must be strings")
            if provider == customer:
                raise ValueError("self-relationship is not allowed")
            for key in ((provider, customer), (customer, provider)):
                if key in table:
                    raise ValueError(f"contradictory relationship: {key}")
            table[(provider, customer)] = "down"
            table[(customer, provider)] = "up"
        elif keys == {"peer_a", "peer_b"}:
            a, b = entry["peer_a"], entry["peer_b"]
            if not (isinstance(a, str) and isinstance(b, str)):
                raise ValueError("AS identifiers must be strings")
            if a == b:
                raise ValueError("self-peer is not allowed")
            for key in ((a, b), (b, a)):
                if key in table:
                    raise ValueError(f"contradictory relationship: {key}")
            table[(a, b)] = "peer"
            table[(b, a)] = "peer"
        else:
            raise ValueError(f"bad relationship object: {entry!r}")
    return table


def classify_edge(table: dict[tuple[str, str], str], a: str, b: str) -> str:
    return table.get((a, b), "unknown")


def find_loop(as_path: list[str]) -> tuple[int, str] | None:
    seen: dict[str, int] = {}
    for idx, asn in enumerate(as_path):
        if asn in seen:
            return idx, asn
        seen[asn] = idx
    return None


def analyse(announcement: dict[str, Any], table: dict[tuple[str, str], str]) -> dict[str, Any] | None:
    aid = announcement["id"]
    as_path = announcement["as_path"]
    origin = announcement.get("origin")
    if not as_path or origin != as_path[0]:
        return {"id": aid, "kind": "bad_origin", "hop_index": 0, "detail": "origin_mismatch"}
    loop = find_loop(as_path)
    if loop is not None:
        idx, asn = loop
        return {"id": aid, "kind": "as_loop", "hop_index": idx, "detail": asn}
    edges = [classify_edge(table, as_path[i], as_path[i + 1]) for i in range(len(as_path) - 1)]
    for idx, kind in enumerate(edges):
        if kind == "unknown":
            return {
                "id": aid,
                "kind": "unknown_link",
                "hop_index": idx,
                "detail": f"{as_path[idx]}->{as_path[idx + 1]}",
            }
    state = "UP"
    for idx, kind in enumerate(edges):
        if state == "UP":
            if kind == "up":
                continue
            if kind == "peer":
                state = "PEER"
                continue
            if kind == "down":
                state = "DOWN"
                continue
        if state == "PEER":
            if kind == "down":
                state = "DOWN"
                continue
            if kind == "up":
                return {"id": aid, "kind": "valley", "hop_index": idx, "detail": "peer_then_up"}
            if kind == "peer":
                return {"id": aid, "kind": "valley", "hop_index": idx, "detail": "peer_then_peer"}
        if state == "DOWN":
            if kind == "down":
                continue
            if kind == "up":
                return {"id": aid, "kind": "valley", "hop_index": idx, "detail": "down_then_up"}
            if kind == "peer":
                return {"id": aid, "kind": "valley", "hop_index": idx, "detail": "down_then_peer"}
    return None


def audit(payload: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise ValueError("payload must be a JSON object")
    relationships = payload.get("as_relationships")
    announcements = payload.get("announcements")
    if not isinstance(relationships, list) or not isinstance(announcements, list):
        raise ValueError("missing required arrays")
    table = build_relationships(relationships)
    valid: list[dict[str, Any]] = []
    violations: list[dict[str, Any]] = []
    by_kind = {key: 0 for key in VIOLATION_KINDS}
    for ann in announcements:
        if not isinstance(ann, dict):
            raise ValueError("announcement must be an object")
        for key in ("id", "prefix", "origin", "as_path"):
            if key not in ann:
                raise ValueError(f"announcement missing key: {key}")
        if not isinstance(ann["as_path"], list) or not all(isinstance(x, str) for x in ann["as_path"]):
            raise ValueError("as_path must be a list of strings")
        result = analyse(ann, table)
        if result is None:
            valid.append({
                "id": ann["id"],
                "prefix": ann["prefix"],
                "as_path": list(ann["as_path"]),
                "pattern": "up*peer?down*",
            })
        else:
            violations.append(result)
            by_kind[result["kind"]] += 1
    return {
        "valid": valid,
        "violations": violations,
        "summary": {
            "announcement_count": len(announcements),
            "valid_count": len(valid),
            "violation_count": len(violations),
            "violations_by_kind": by_kind,
        },
    }


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 2:
        print("usage: python -m bgpaudit.audit INPUT.json OUTPUT.json", file=sys.stderr)
        return 2
    try:
        with open(args[0], encoding="utf-8") as handle:
            payload = json.load(handle)
        report = audit(payload)
    except (ValueError, KeyError, TypeError) as exc:
        print(f"audit error: {exc}", file=sys.stderr)
        return 2
    with open(args[1], "w", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2, sort_keys=True)
        handle.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
PYCODE
