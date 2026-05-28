# harbor-task epub-spine-anchor-rewriter
"""Starter implementation for the EPUB anchor rewriter task."""

from __future__ import annotations

import json
import sys


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 2:
        return 2
    with open(args[1], "w", encoding="utf-8") as handle:
        json.dump({"links": [], "summary": {"link_count": 0, "rewritten": 0, "spine": 0, "missing_anchor": 0, "missing_document": 0, "unspined_document": 0}}, handle)
        handle.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
