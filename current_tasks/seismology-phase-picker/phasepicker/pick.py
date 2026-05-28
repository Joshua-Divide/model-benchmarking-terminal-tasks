"""Broken starter for the seismology phase picker task."""

from __future__ import annotations

import json
import sys


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv if argv is None else argv)
    if len(args) != 3:
        print("usage: python -m phasepicker.pick INPUT.json OUTPUT.json", file=sys.stderr)
        return 2
    with open(args[1], "r", encoding="utf-8") as handle:
        json.load(handle)
    with open(args[2], "w", encoding="utf-8") as handle:
        json.dump({"ok": True, "errors": [], "picks": [], "station_metrics": []}, handle, sort_keys=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
