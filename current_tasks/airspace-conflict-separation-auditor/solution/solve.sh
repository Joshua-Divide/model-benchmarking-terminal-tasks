# harbor-task airspace-conflict-separation-auditor
#!/usr/bin/env bash
set -euo pipefail

script_dir="$(cd "$(dirname "$0")" && pwd)"
task_root=""
for candidate in "$PWD" "$script_dir/.." "/workspace" "/app" "/task"; do
  if [ -f "$candidate/airspaceaudit/audit.py" ]; then
    task_root="$(cd "$candidate" && pwd)"
    break
  fi
done
if [ -z "$task_root" ]; then
  echo "could not locate task root containing airspaceaudit/audit.py" >&2
  exit 1
fi

cd "$task_root"
cat > airspaceaudit/audit.py <<'PYCODE'
from __future__ import annotations

import json
import sys

def solve_payload(payload: dict) -> dict:
    limit = payload.get("limits", [0, 0])
    start_limit, end_limit = int(limit[0]), int(limit[1])
    rules = payload.get("rules", [])
    errors = []
    endpoints = {start_limit, end_limit}
    normalized = []
    for pos, rule in enumerate(rules):
        start, end = int(rule.get("range", [0, 0])[0]), int(rule.get("range", [0, 0])[1])
        rid = str(rule.get("id", pos))
        if start < start_limit or end > end_limit or start >= end:
            errors.append({"code": "bad_range", "path": f"rules[{pos}]", "detail": rid})
            continue
        endpoints.update([start, end])
        normalized.append({"id": rid, "start": start, "end": end, "priority": int(rule.get("priority", 0)), "action": str(rule.get("action", "deny")), "pos": pos})

    segments = []
    winners = set()
    points = sorted(endpoints)
    for a, b in zip(points, points[1:]):
        if a == b:
            continue
        active = [r for r in normalized if r["start"] <= a and b <= r["end"]]
        if not active:
            segments.append({"start": a, "end": b, "action": "gap", "rule_id": None})
            continue
        active.sort(key=lambda r: (-r["priority"], r["pos"], r["id"]))
        win = active[0]
        winners.add(win["id"])
        if segments and segments[-1]["action"] == win["action"] and segments[-1]["rule_id"] == win["id"] and segments[-1]["end"] == a:
            segments[-1]["end"] = b
        else:
            segments.append({"start": a, "end": b, "action": win["action"], "rule_id": win["id"]})

    shadowed = [r["id"] for r in normalized if r["id"] not in winners]
    for rid in shadowed:
        errors.append({"code": "shadowed_rule", "path": "rules", "detail": rid})
    covered = sum(seg["end"] - seg["start"] for seg in segments if seg["action"] != "gap")
    gaps = sum(1 for seg in segments if seg["action"] == "gap")
    summary = {"covered_length": covered, "gap_count": gaps, "shadowed_count": len(shadowed), "segment_count": len(segments)}
    return {"valid": not errors, "summary": summary, "items": segments, "errors": errors}


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 2:
        print("usage: python -m airspaceaudit.audit INPUT.json OUTPUT.json", file=sys.stderr)
        return 2
    try:
        with open(args[0], encoding="utf-8") as handle:
            payload = json.load(handle)
        if not isinstance(payload, dict):
            raise ValueError("top-level JSON value must be an object")
        output = solve_payload(payload)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"input error: {exc}", file=sys.stderr)
        return 2
    with open(args[1], "w", encoding="utf-8") as handle:
        json.dump(output, handle, indent=2, sort_keys=True)
        handle.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
PYCODE
