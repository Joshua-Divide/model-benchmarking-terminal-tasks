# harbor-task x509-chain-validator
"""Starter implementation for the X.509 chain validator task."""

from __future__ import annotations

import json
import sys


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 2:
        print("usage: python -m certchain.verify INPUT.json OUTPUT.json", file=sys.stderr)
        return 2
    placeholder = {"valid": True, "chain": [], "depth": 0, "errors": []}
    with open(args[1], "w", encoding="utf-8") as handle:
        json.dump(placeholder, handle, indent=2, sort_keys=True)
        handle.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
