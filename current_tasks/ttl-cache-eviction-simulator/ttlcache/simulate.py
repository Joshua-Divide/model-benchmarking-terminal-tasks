"""Starter stub for the TTL cache eviction simulator task."""

from __future__ import annotations

import json
import sys


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 2:
        print("usage: python -m ttlcache.simulate INPUT.json OUTPUT.json", file=sys.stderr)
        return 2
    stub = {
        "operations": [],
        "final_state": {"entries": [], "total_bytes": 0},
        "stats": {"hits": 0, "misses": 0, "evictions": 0, "expirations": 0},
        "errors": [],
        "valid": True,
    }
    with open(args[1], "w", encoding="utf-8") as h:
        json.dump(stub, h, indent=2, sort_keys=True)
        h.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
