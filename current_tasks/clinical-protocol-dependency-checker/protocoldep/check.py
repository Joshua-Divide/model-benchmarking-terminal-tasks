"""Starter implementation for this Harbor task."""

from __future__ import annotations

import json
import sys


def solve_payload(payload: dict) -> dict:
    return {"valid": True, "summary": {'node_count': 0, 'hard_edges': 0, 'soft_edges_used': 0, 'soft_edges_dropped': 0}, "items": [], "errors": []}


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 2:
        print("usage: python -m protocoldep.check INPUT.json OUTPUT.json", file=sys.stderr)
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
