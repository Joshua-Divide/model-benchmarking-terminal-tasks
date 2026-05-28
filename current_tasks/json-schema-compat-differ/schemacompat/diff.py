# harbor-task json-schema-compat-differ
"""Starter implementation for the JSON Schema compatibility differ task."""

from __future__ import annotations

import json
import sys


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 3:
        return 2
    report = {
        "compatible": True,
        "breaking_changes": [],
        "warnings": [],
        "summary": {"breaking_count": 0, "warning_count": 0},
    }
    with open(args[2], "w", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2, sort_keys=True)
        handle.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
