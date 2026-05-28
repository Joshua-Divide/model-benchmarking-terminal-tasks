"""Starter stub for the g-code path compactor task."""

from __future__ import annotations

import json
import sys


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 2:
        print("usage: python -m gcodec.compact INPUT.json OUTPUT.json", file=sys.stderr)
        return 2
    stub = {
        "compacted": [],
        "stats": {"input_lines": 0, "output_lines": 0, "moves_merged": 0, "arcs_validated": 0},
        "errors": [],
        "valid": True,
    }
    with open(args[1], "w", encoding="utf-8") as h:
        json.dump(stub, h, indent=2, sort_keys=True)
        h.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
