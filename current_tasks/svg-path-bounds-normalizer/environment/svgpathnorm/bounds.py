# harbor-task svg-path-bounds-normalizer
"""Starter implementation for the SVG path bounds normalizer task."""

from __future__ import annotations

import json
import sys


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 2:
        return 2
    with open(args[1], "w", encoding="utf-8") as handle:
        json.dump({"bounds": {}, "normalized_path": "", "scale": 1, "translate": {"x": 0, "y": 0}, "commands": 0}, handle)
        handle.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
