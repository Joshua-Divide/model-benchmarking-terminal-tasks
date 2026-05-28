# harbor-task graphql-query-cost-meter
"""Starter for the GraphQL query cost meter task."""

from __future__ import annotations

import json
import sys


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 2:
        print("usage: python -m gqlcost.meter INPUT.json OUTPUT.json", file=sys.stderr)
        return 2
    stub = {"valid": True, "total_cost": 0, "max_depth": 0, "field_costs": [], "errors": []}
    with open(args[1], "w", encoding="utf-8") as handle:
        json.dump(stub, handle, indent=2, sort_keys=True)
        handle.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
