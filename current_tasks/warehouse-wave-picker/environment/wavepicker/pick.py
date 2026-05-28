# harbor-task warehouse-wave-picker
"""Starter implementation for the warehouse wave picker task."""

from __future__ import annotations

import json
import sys


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 2:
        return 2
    with open(args[1], "w", encoding="utf-8") as handle:
        json.dump({"waves": [], "unassigned": [], "summary": {"assigned_orders": 0, "unassigned_orders": 0, "wave_count": 0, "total_score": 0}}, handle)
        handle.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
