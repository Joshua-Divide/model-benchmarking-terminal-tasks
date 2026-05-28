# harbor-task bgp-route-leak-auditor
"""Starter implementation for the BGP route-leak auditor task."""

from __future__ import annotations

import json
import sys


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 2:
        print("usage: python -m bgpaudit.audit INPUT.json OUTPUT.json", file=sys.stderr)
        return 2
    placeholder = {
        "valid": [],
        "violations": [],
        "summary": {
            "announcement_count": 0,
            "valid_count": 0,
            "violation_count": 0,
            "violations_by_kind": {},
        },
    }
    with open(args[1], "w", encoding="utf-8") as handle:
        json.dump(placeholder, handle, indent=2, sort_keys=True)
        handle.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
