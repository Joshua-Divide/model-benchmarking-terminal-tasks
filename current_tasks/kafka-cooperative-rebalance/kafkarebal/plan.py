"""Starter stub for the kafka cooperative rebalance planner."""

from __future__ import annotations

import json
import sys


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 2:
        print("usage: python -m kafkarebal.plan INPUT.json OUTPUT.json", file=sys.stderr)
        return 2
    stub = {
        "generation": 0,
        "protocol": "cooperative-sticky",
        "assignments": [],
        "pending_assignment": [],
        "unassigned": [],
        "errors": [],
        "valid": True,
    }
    with open(args[1], "w", encoding="utf-8") as h:
        json.dump(stub, h, indent=2, sort_keys=True)
        h.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
