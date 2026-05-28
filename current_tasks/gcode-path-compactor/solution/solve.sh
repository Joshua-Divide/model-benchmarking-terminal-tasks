#!/usr/bin/env bash
# harbor-task gcode-path-compactor
set -euo pipefail

script_dir="$(cd "$(dirname "$0")" && pwd)"
task_root=""
for candidate in "$PWD" "$script_dir/.." "/workspace" "/app" "/task"; do
  if [ -f "$candidate/gcodec/compact.py" ]; then
    task_root="$(cd "$candidate" && pwd)"
    break
  fi
done
if [ -z "$task_root" ]; then
  echo "could not locate task root containing gcodec/compact.py" >&2
  exit 1
fi

cd "$task_root"
cat > gcodec/compact.py <<'PYCODE'
from __future__ import annotations

import json
import math
import re
import sys
from typing import Any

LINE_RE = re.compile(r"^G([0-3])((?:\s+[XYZIJF]-?\d+(?:\.\d+)?)*)$", re.IGNORECASE)
TOKEN_RE = re.compile(r"([XYZIJF])(-?\d+(?:\.\d+)?)", re.IGNORECASE)
UNSUPPORTED_RE = re.compile(r"^G\d+", re.IGNORECASE)


def parse_line(raw: str) -> tuple[str, dict[str, float]] | None:
    s = raw.strip().upper()
    m = LINE_RE.match(s)
    if not m:
        return None
    op = "G" + m.group(1)
    tokens = TOKEN_RE.findall(m.group(2))
    args = {k: float(v) for k, v in tokens}
    return op, args


def fmt_num(x: float) -> str:
    if abs(x - round(x)) < 1e-9:
        return str(int(round(x)))
    return ("%.6f" % x).rstrip("0").rstrip(".")


def render(op: str, args: dict[str, float]) -> str:
    parts = [op]
    for k in ("X", "Y", "Z", "I", "J", "F"):
        if k in args:
            parts.append(f"{k}{fmt_num(args[k])}")
    return " ".join(parts)


def compact(payload: dict[str, Any]) -> dict[str, Any]:
    lines = payload.get("lines", []) or []
    tol = payload.get("tolerance", {}) or {}
    collinear_deg = float(tol.get("collinear_deg", 0.5))
    radius_tol = float(tol.get("radius_tol", 0.01))

    errors: list[dict[str, Any]] = []
    moves: list[dict[str, Any]] = []
    state = {"X": None, "Y": None, "Z": None, "F": None}
    arcs_validated = 0

    for i, raw in enumerate(lines):
        s = raw.strip().upper()
        if not s:
            continue
        parsed = parse_line(s)
        if parsed is None:
            if UNSUPPORTED_RE.match(s):
                errors.append({"kind": "unsupported_gcode", "detail": s})
            else:
                errors.append({"kind": "invalid_line", "detail": s})
            continue
        op, args = parsed
        start = dict(state)
        # Compute end position by overlaying args on modal state
        end = dict(start)
        for k in ("X", "Y", "Z", "F"):
            if k in args:
                end[k] = args[k]
        if end["X"] is None or end["Y"] is None:
            errors.append({"kind": "missing_modal_state", "detail": s})
            continue
        # Arc validation
        if op in ("G2", "G3"):
            if "I" not in args or "J" not in args:
                errors.append({"kind": "invalid_line", "detail": f"arc without I/J: {s}"})
                continue
            sx, sy = start["X"], start["Y"]
            if sx is None or sy is None:
                errors.append({"kind": "missing_modal_state", "detail": s})
                continue
            i_ = args["I"]
            j_ = args["J"]
            cx = sx + i_
            cy = sy + j_
            r_start = math.hypot(i_, j_)
            r_end = math.hypot(end["X"] - cx, end["Y"] - cy)
            if abs(r_start - r_end) > radius_tol:
                errors.append({"kind": "arc_radius_mismatch", "detail": f"line {i}: {abs(r_start - r_end):.4f}"})
            else:
                arcs_validated += 1
        moves.append({"op": op, "args": dict(args), "start": dict(start), "end": dict(end)})
        # Update modal state
        state = end

    # Greedy merge G1 runs
    merged: list[dict[str, Any]] = []
    moves_merged_count = 0
    i = 0
    while i < len(moves):
        cur = moves[i]
        if cur["op"] != "G1":
            merged.append(cur)
            i += 1
            continue
        j = i + 1
        combined = dict(cur)
        while j < len(moves):
            nxt = moves[j]
            if nxt["op"] != "G1":
                break
            # Check F equality (modal): both have same effective F
            if combined["end"].get("F") != nxt["end"].get("F"):
                break
            # Compute direction of combined so far
            cdx = combined["end"]["X"] - combined["start"]["X"]
            cdy = combined["end"]["Y"] - combined["start"]["Y"]
            ndx = nxt["end"]["X"] - nxt["start"]["X"]
            ndy = nxt["end"]["Y"] - nxt["start"]["Y"]
            cmag = math.hypot(cdx, cdy)
            nmag = math.hypot(ndx, ndy)
            if cmag < 1e-9 or nmag < 1e-9:
                break
            dot = (cdx * ndx + cdy * ndy) / (cmag * nmag)
            dot = max(-1.0, min(1.0, dot))
            angle = math.degrees(math.acos(dot))
            if angle > collinear_deg:
                break
            # Merge: extend combined.end to nxt.end, keep nxt.args (X,Y,Z,F take from end)
            new_args = dict(nxt["args"])
            combined = {
                "op": "G1",
                "args": new_args,
                "start": combined["start"],
                "end": nxt["end"],
            }
            moves_merged_count += 1
            j += 1
        merged.append(combined)
        i = j

    # Render output lines
    compacted_lines: list[str] = []
    for m in merged:
        # Emit X, Y, Z (if changed), F (if changed)
        args_to_emit: dict[str, float] = {}
        for k in ("X", "Y", "Z"):
            if m["end"].get(k) is not None and (m["start"].get(k) != m["end"].get(k) or m["op"] in ("G0",)):
                args_to_emit[k] = m["end"][k]
        # For G1/G0/G2/G3 always emit X,Y if defined
        if m["op"] in ("G0", "G1", "G2", "G3"):
            if m["end"].get("X") is not None:
                args_to_emit["X"] = m["end"]["X"]
            if m["end"].get("Y") is not None:
                args_to_emit["Y"] = m["end"]["Y"]
        if "I" in m["args"]:
            args_to_emit["I"] = m["args"]["I"]
        if "J" in m["args"]:
            args_to_emit["J"] = m["args"]["J"]
        if "F" in m["args"]:
            args_to_emit["F"] = m["args"]["F"]
        compacted_lines.append(render(m["op"], args_to_emit))

    return {
        "compacted": compacted_lines,
        "stats": {
            "input_lines": len(lines),
            "output_lines": len(compacted_lines),
            "moves_merged": moves_merged_count,
            "arcs_validated": arcs_validated,
        },
        "errors": errors,
        "valid": not errors,
    }


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 2:
        print("usage: python -m gcodec.compact INPUT.json OUTPUT.json", file=sys.stderr)
        return 2
    try:
        with open(args[0], encoding="utf-8") as h:
            payload = json.load(h)
        out = compact(payload)
    except (ValueError, KeyError, TypeError) as exc:
        print(f"compact error: {exc}", file=sys.stderr)
        return 2
    with open(args[1], "w", encoding="utf-8") as h:
        json.dump(out, h, indent=2, sort_keys=True)
        h.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
PYCODE
