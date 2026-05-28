"""Broken starter for the GeoTIFF tile pyramid task."""

from __future__ import annotations

import json
import sys


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv if argv is None else argv)
    if len(args) != 3:
        print("usage: python -m geopyramid.index INPUT.json OUTPUT.json", file=sys.stderr)
        return 2
    with open(args[1], "r", encoding="utf-8") as handle:
        json.load(handle)
    with open(args[2], "w", encoding="utf-8") as handle:
        json.dump({"ok": True, "errors": [], "rasters": [], "tiles": []}, handle, sort_keys=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
