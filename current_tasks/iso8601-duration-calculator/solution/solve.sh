#!/usr/bin/env bash
# harbor-task iso8601-duration-calculator
set -euo pipefail

script_dir="$(cd "$(dirname "$0")" && pwd)"
task_root=""
for candidate in "$PWD" "$script_dir/.." "/workspace" "/app" "/task"; do
  if [ -f "$candidate/isodur/calc.py" ]; then
    task_root="$(cd "$candidate" && pwd)"
    break
  fi
done
if [ -z "$task_root" ]; then
  echo "could not locate task root containing isodur/calc.py" >&2
  exit 1
fi

cd "$task_root"
cat > isodur/calc.py <<'PYCODE'
from __future__ import annotations

import calendar
import json
import re
import sys
from datetime import datetime, timedelta
from typing import Any

DUR_RE = re.compile(r"^P(?:(\d+)Y)?(?:(\d+)M)?(?:(\d+)W)?(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?$")
ANCHOR_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})Z$")


def parse_duration(s: str) -> dict[str, int] | None:
    m = DUR_RE.match(s)
    if not m:
        return None
    y, mo, w, d, h, mi, se = m.groups()
    parts = {
        "Y": int(y or 0),
        "M": int(mo or 0),
        "W": int(w or 0),
        "D": int(d or 0),
        "H": int(h or 0),
        "MI": int(mi or 0),
        "S": int(se or 0),
    }
    # Need at least one nonzero (or any unit declared)
    if sum(parts.values()) == 0:
        return None
    # T separator must precede any HMS
    if "T" not in s and (parts["H"] or parts["MI"] or parts["S"]):
        return None
    return parts


def is_calendar_bearing(d: dict[str, int]) -> bool:
    return d["Y"] > 0 or d["M"] > 0 or d["W"] > 0


def duration_seconds(d: dict[str, int]) -> int:
    return d["D"] * 86400 + d["H"] * 3600 + d["MI"] * 60 + d["S"]


def parse_anchor(s: str) -> datetime | None:
    m = ANCHOR_RE.match(s)
    if not m:
        return None
    try:
        return datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)),
                        int(m.group(4)), int(m.group(5)), int(m.group(6)))
    except ValueError:
        return None


def fmt_anchor(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def shift_calendar(dt: datetime, years: int, months: int) -> datetime:
    total_months = dt.year * 12 + (dt.month - 1) + years * 12 + months
    new_year = total_months // 12
    new_month = (total_months % 12) + 1
    last_day = calendar.monthrange(new_year, new_month)[1]
    new_day = min(dt.day, last_day)
    return dt.replace(year=new_year, month=new_month, day=new_day)


def add_duration(dt: datetime, d: dict[str, int], sign: int) -> datetime:
    dt = shift_calendar(dt, sign * d["Y"], sign * d["M"])
    dt = dt + timedelta(
        weeks=sign * d["W"],
        days=sign * d["D"],
        hours=sign * d["H"],
        minutes=sign * d["MI"],
        seconds=sign * d["S"],
    )
    return dt


def calc(payload: dict[str, Any]) -> dict[str, Any]:
    ops = payload.get("operations", []) or []
    results: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []

    for op in ops:
        oid = op["id"]
        kind = op["op"]
        if kind in ("add", "subtract"):
            dur = parse_duration(op["duration"])
            anchor = parse_anchor(op["anchor"])
            if dur is None:
                errors.append({"id": oid, "kind": "invalid_duration", "detail": op["duration"]})
                continue
            if anchor is None:
                errors.append({"id": oid, "kind": "invalid_anchor", "detail": op["anchor"]})
                continue
            sign = 1 if kind == "add" else -1
            new_dt = add_duration(anchor, dur, sign)
            results.append({"id": oid, "kind": kind, "result": fmt_anchor(new_dt)})
        elif kind == "compare":
            a = parse_duration(op["a"])
            b = parse_duration(op["b"])
            if a is None:
                errors.append({"id": oid, "kind": "invalid_duration", "detail": op["a"]})
                continue
            if b is None:
                errors.append({"id": oid, "kind": "invalid_duration", "detail": op["b"]})
                continue
            if is_calendar_bearing(a) or is_calendar_bearing(b):
                results.append({"id": oid, "kind": "compare", "result": "incomparable"})
            else:
                sa = duration_seconds(a)
                sb = duration_seconds(b)
                if sa < sb:
                    r = "less"
                elif sa > sb:
                    r = "greater"
                else:
                    r = "equal"
                results.append({"id": oid, "kind": "compare", "result": r})
        else:
            errors.append({"id": oid, "kind": "unknown_op", "detail": kind})

    return {
        "results": results,
        "errors": errors,
        "valid": not errors,
    }


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 2:
        print("usage: python -m isodur.calc INPUT.json OUTPUT.json", file=sys.stderr)
        return 2
    try:
        with open(args[0], encoding="utf-8") as h:
            payload = json.load(h)
        out = calc(payload)
    except (ValueError, KeyError, TypeError) as exc:
        print(f"calc error: {exc}", file=sys.stderr)
        return 2
    with open(args[1], "w", encoding="utf-8") as h:
        json.dump(out, h, indent=2, sort_keys=True)
        h.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
PYCODE
