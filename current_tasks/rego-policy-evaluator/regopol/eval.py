"""Starter stub for the rego policy evaluator task."""

from __future__ import annotations

import json
import sys


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 2:
        print("usage: python -m regopol.eval INPUT.json OUTPUT.json", file=sys.stderr)
        return 2
    stub = {"evaluations": {}, "errors": [], "valid": True}
    with open(args[1], "w", encoding="utf-8") as h:
        json.dump(stub, h, indent=2, sort_keys=True)
        h.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
