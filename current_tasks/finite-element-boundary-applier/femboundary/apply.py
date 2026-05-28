"""Broken starter for the finite-element boundary task."""

from __future__ import annotations

import json
import sys


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv if argv is None else argv)
    if len(args) != 3:
        print("usage: python -m femboundary.apply INPUT.json OUTPUT.json", file=sys.stderr)
        return 2
    with open(args[1], "r", encoding="utf-8") as handle:
        json.load(handle)
    result = {
        "ok": True,
        "errors": [],
        "dofs": [],
        "modified_stiffness": [],
        "modified_load": [],
        "prescribed": [],
        "applied_loads": [],
    }
    with open(args[2], "w", encoding="utf-8") as handle:
        json.dump(result, handle, sort_keys=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
