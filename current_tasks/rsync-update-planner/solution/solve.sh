#!/usr/bin/env bash
# harbor-task rsync-update-planner
set -euo pipefail

script_dir="$(cd "$(dirname "$0")" && pwd)"
task_root=""
for candidate in "$PWD" "$script_dir/.." "/workspace" "/app" "/task"; do
  if [ -f "$candidate/rsyncplan/planner.py" ]; then
    task_root="$(cd "$candidate" && pwd)"
    break
  fi
done
if [ -z "$task_root" ]; then
  echo "could not locate task root containing rsyncplan/planner.py" >&2
  exit 1
fi

cd "$task_root"
cat > rsyncplan/planner.py <<'PYCODE'
from __future__ import annotations

import json
import sys
from typing import Any


def plan(payload: dict[str, Any]) -> dict[str, Any]:
    source_tree = payload.get("source_tree", []) or []
    dest_tree = payload.get("dest_tree", []) or []
    link_dest_trees = payload.get("link_dest_trees", []) or []
    options = payload.get("options", {}) or {}
    checksum_mode = bool(options.get("checksum", False))
    size_only = bool(options.get("size_only", False))
    delete_opt = bool(options.get("delete", False))
    inplace = bool(options.get("inplace", False))

    errors: list[dict[str, Any]] = []

    def index(tree: list[dict[str, Any]], label: str) -> dict[str, dict[str, Any]]:
        idx: dict[str, dict[str, Any]] = {}
        for f in tree:
            p = f["path"]
            if p in idx:
                errors.append({"kind": "duplicate_path", "detail": f"{label}:{p}"})
            idx[p] = f
        return idx

    src_idx = index(source_tree, "source")
    dst_idx = index(dest_tree, "dest")
    ld_idxes: list[dict[str, dict[str, Any]]] = []
    for i, ld in enumerate(link_dest_trees):
        ld_idxes.append(index(ld, f"linkdest-{i}"))

    if checksum_mode and size_only:
        errors.append({"kind": "conflicting_options", "detail": "checksum and size_only both true"})
        return {
            "operations": [],
            "stats": {"transfer": 0, "skip": 0, "hardlink": 0, "delete": 0, "total_bytes_transferred": 0},
            "errors": errors,
            "valid": False,
        }

    def identical(a: dict[str, Any], b: dict[str, Any]) -> bool:
        if checksum_mode:
            return a["checksum"] == b["checksum"]
        if size_only:
            return a["size"] == b["size"]
        return a["size"] == b["size"] and a["mtime"] == b["mtime"]

    operations: list[dict[str, Any]] = []
    stats = {"transfer": 0, "skip": 0, "hardlink": 0, "delete": 0, "total_bytes_transferred": 0}

    for path, src in src_idx.items():
        if path in dst_idx and identical(src, dst_idx[path]):
            op = {"path": path, "op": "skip", "source": "primary"}
            stats["skip"] += 1
        elif path in dst_idx:
            op = {"path": path, "op": "transfer", "source": "primary"}
            stats["transfer"] += 1
            stats["total_bytes_transferred"] += int(src["size"])
            if inplace:
                op["inplace"] = True
        else:
            found_link = None
            for i, ld in enumerate(ld_idxes):
                if path in ld and identical(src, ld[path]):
                    found_link = i
                    break
            if found_link is not None:
                op = {"path": path, "op": "hardlink", "source": f"linkdest-{found_link}"}
                stats["hardlink"] += 1
            else:
                op = {"path": path, "op": "transfer", "source": "primary"}
                stats["transfer"] += 1
                stats["total_bytes_transferred"] += int(src["size"])
                if inplace:
                    op["inplace"] = True
        operations.append(op)

    if delete_opt:
        for path in dst_idx:
            if path not in src_idx:
                operations.append({"path": path, "op": "delete", "source": "primary"})
                stats["delete"] += 1

    operations.sort(key=lambda x: x["path"])

    return {
        "operations": operations,
        "stats": stats,
        "errors": errors,
        "valid": not errors,
    }


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 2:
        print("usage: python -m rsyncplan.planner INPUT.json OUTPUT.json", file=sys.stderr)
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
