# harbor-task collab-canvas-lamport-compactor
#!/usr/bin/env bash
set -euo pipefail

script_dir="$(cd "$(dirname "$0")" && pwd)"
task_root=""
for candidate in "$PWD" "$script_dir/.." "/workspace" "/app" "/task"; do
  if [ -f "$candidate/canvasclock/compact.py" ]; then
    task_root="$(cd "$candidate" && pwd)"
    break
  fi
done
if [ -z "$task_root" ]; then
  echo "could not locate task root containing canvasclock/compact.py" >&2
  exit 1
fi

cd "$task_root"
cat > canvasclock/compact.py <<'PYCODE'
from __future__ import annotations

import json
import sys

def _dot_text(dot):
    return f"{dot[0]}:{dot[1]}"


def _seen_covers(seen, dot):
    return int(seen.get(dot[0], 0)) >= int(dot[1])


def solve_payload(payload: dict) -> dict:
    adds = payload.get("adds", [])
    removes = payload.get("removes", [])
    frontier = payload.get("frontier", {}) or {}
    errors = []
    add_by_dot = {}
    add_order = []

    for pos, add in enumerate(adds):
        dot = add.get("dot")
        path = f"adds[{pos}]"
        if not isinstance(dot, list) or len(dot) != 2 or not isinstance(dot[0], str) or not isinstance(dot[1], int) or dot[1] < 1:
            errors.append({"code": "bad_dot", "path": path, "detail": str(dot)})
            continue
        key = tuple(dot)
        if key in add_by_dot:
            errors.append({"code": "duplicate_dot", "path": path, "detail": _dot_text(dot)})
            continue
        add_by_dot[key] = {"element": str(add.get("element", "")), "dot": key}
        add_order.append(key)

    removed = set()
    for pos, rem in enumerate(removes):
        elem = str(rem.get("element", ""))
        explicit = {tuple(d) for d in rem.get("dots", []) if isinstance(d, list) and len(d) == 2}
        seen = rem.get("seen", {}) or {}
        for key, add in add_by_dot.items():
            if add["element"] != elem:
                continue
            if key in explicit or _seen_covers(seen, key):
                removed.add(key)

    live_by_element = {}
    for key in add_order:
        if key not in removed:
            live_by_element.setdefault(add_by_dot[key]["element"], []).append(_dot_text(key))

    compactable = [key for key in removed if _seen_covers(frontier, key)]
    items = [
        {"element": element, "dots": sorted(dots)}
        for element, dots in sorted(live_by_element.items(), key=lambda pair: pair[0])
    ]
    summary = {
        "live_elements": len(items),
        "live_tags": sum(len(item["dots"]) for item in items),
        "removed_tags": len(removed),
        "compactable_tags": len(compactable),
    }
    return {"valid": not errors, "summary": summary, "items": items, "errors": errors}


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 2:
        print("usage: python -m canvasclock.compact INPUT.json OUTPUT.json", file=sys.stderr)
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
