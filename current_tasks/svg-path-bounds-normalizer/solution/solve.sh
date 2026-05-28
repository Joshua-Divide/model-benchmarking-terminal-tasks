#!/usr/bin/env bash
# harbor-task svg-path-bounds-normalizer
set -euo pipefail

script_dir="$(cd "$(dirname "$0")" && pwd)"
task_root=""
for candidate in "$PWD" "$script_dir/.." "/workspace" "/app" "/task"; do
  if [ -f "$candidate/svgpathnorm/bounds.py" ]; then task_root="$(cd "$candidate" && pwd)"; break; fi
done
if [ -z "$task_root" ]; then echo "could not locate task root containing svgpathnorm/bounds.py" >&2; exit 1; fi
cd "$task_root"
cat > svgpathnorm/bounds.py <<'PYCODE'
from __future__ import annotations

import json
import math
import re
import sys
from typing import Any

TOKEN_RE = re.compile(r"[MmLlHhVvCcQqZz]|[-+]?(?:\d+\.\d*|\.\d+|\d+)(?:[eE][-+]?\d+)?")
ARITY = {"M": 2, "L": 2, "H": 1, "V": 1, "C": 6, "Q": 4}


def is_cmd(tok: str) -> bool:
    return len(tok) == 1 and tok.isalpha()


def parse_path(text: str) -> list[tuple[str, list[float]]]:
    tokens = TOKEN_RE.findall(text)
    if not tokens or "".join(tokens).replace(",", "") == "":
        raise ValueError("empty path")
    out: list[tuple[str, list[float]]] = []
    i = 0
    cmd: str | None = None
    while i < len(tokens):
        if is_cmd(tokens[i]):
            cmd = tokens[i]
            i += 1
            if cmd.upper() == "Z":
                out.append((cmd, []))
                cmd = None
                continue
            if cmd.upper() not in ARITY:
                raise ValueError("unsupported command")
        if cmd is None:
            raise ValueError("missing command")
        upper = cmd.upper()
        arity = ARITY[upper]
        first = True
        while i < len(tokens) and not is_cmd(tokens[i]):
            if i + arity > len(tokens) or any(is_cmd(t) for t in tokens[i:i + arity]):
                raise ValueError("not enough coordinates")
            vals = [float(t) for t in tokens[i:i + arity]]
            emit = cmd
            if upper == "M" and not first:
                emit = "l" if cmd.islower() else "L"
            out.append((emit, vals))
            i += arity
            first = False
            if upper in {"H", "V", "C", "Q", "L", "M"}:
                continue
    return out


def qpoint(p0: float, p1: float, p2: float, t: float) -> float:
    return (1 - t) ** 2 * p0 + 2 * (1 - t) * t * p1 + t ** 2 * p2


def cpoint(p0: float, p1: float, p2: float, p3: float, t: float) -> float:
    return (1 - t) ** 3 * p0 + 3 * (1 - t) ** 2 * t * p1 + 3 * (1 - t) * t ** 2 * p2 + t ** 3 * p3


def q_extrema(p0: float, p1: float, p2: float) -> list[float]:
    den = p0 - 2 * p1 + p2
    if den == 0:
        return []
    t = (p0 - p1) / den
    return [t] if 0 < t < 1 else []


def c_extrema(p0: float, p1: float, p2: float, p3: float) -> list[float]:
    a = -p0 + 3 * p1 - 3 * p2 + p3
    b = 2 * (p0 - 2 * p1 + p2)
    c = -p0 + p1
    if abs(a) < 1e-12:
        if abs(b) < 1e-12:
            return []
        t = -c / b
        return [t] if 0 < t < 1 else []
    disc = b * b - 4 * a * c
    if disc < -1e-12:
        return []
    disc = max(0.0, disc)
    root = math.sqrt(disc)
    vals = [(-b + root) / (2 * a), (-b - root) / (2 * a)]
    return [t for t in vals if 0 < t < 1]


def absolute(commands: list[tuple[str, list[float]]]) -> tuple[list[tuple[str, list[float]]], list[tuple[float, float]]]:
    x = y = sx = sy = 0.0
    emitted: list[tuple[str, list[float]]] = []
    pts: list[tuple[float, float]] = []
    started = False
    for cmd, vals in commands:
        rel = cmd.islower()
        u = cmd.upper()
        if u == "M":
            x = vals[0] + (x if rel else 0)
            y = vals[1] + (y if rel else 0)
            sx, sy = x, y
            started = True
            emitted.append(("M", [x, y]))
            pts.append((x, y))
        elif not started:
            raise ValueError("path must start with moveto")
        elif u == "L":
            x2 = vals[0] + (x if rel else 0)
            y2 = vals[1] + (y if rel else 0)
            emitted.append(("L", [x2, y2]))
            pts.extend([(x, y), (x2, y2)])
            x, y = x2, y2
        elif u == "H":
            x2 = vals[0] + (x if rel else 0)
            emitted.append(("L", [x2, y]))
            pts.extend([(x, y), (x2, y)])
            x = x2
        elif u == "V":
            y2 = vals[0] + (y if rel else 0)
            emitted.append(("L", [x, y2]))
            pts.extend([(x, y), (x, y2)])
            y = y2
        elif u == "Q":
            x1 = vals[0] + (x if rel else 0); y1 = vals[1] + (y if rel else 0)
            x2 = vals[2] + (x if rel else 0); y2 = vals[3] + (y if rel else 0)
            emitted.append(("Q", [x1, y1, x2, y2]))
            pts.extend([(x, y), (x2, y2)])
            for t in set(q_extrema(x, x1, x2) + q_extrema(y, y1, y2)):
                pts.append((qpoint(x, x1, x2, t), qpoint(y, y1, y2, t)))
            x, y = x2, y2
        elif u == "C":
            x1 = vals[0] + (x if rel else 0); y1 = vals[1] + (y if rel else 0)
            x2 = vals[2] + (x if rel else 0); y2 = vals[3] + (y if rel else 0)
            x3 = vals[4] + (x if rel else 0); y3 = vals[5] + (y if rel else 0)
            emitted.append(("C", [x1, y1, x2, y2, x3, y3]))
            pts.extend([(x, y), (x3, y3)])
            for t in set(c_extrema(x, x1, x2, x3) + c_extrema(y, y1, y2, y3)):
                pts.append((cpoint(x, x1, x2, x3, t), cpoint(y, y1, y2, y3, t)))
            x, y = x3, y3
        elif u == "Z":
            emitted.append(("Z", []))
            pts.extend([(x, y), (sx, sy)])
            x, y = sx, sy
        else:
            raise ValueError("unsupported command")
    return emitted, pts


def rnd(value: float, precision: int) -> float:
    r = round(value, precision)
    return 0 if r == 0 else r


def fmt(value: float, precision: int) -> str:
    text = f"{rnd(value, precision):.{precision}f}"
    return text.rstrip("0").rstrip(".") or "0"


def transform_path(commands: list[tuple[str, list[float]]], scale: float, tx: float, ty: float, precision: int) -> str:
    parts: list[str] = []
    for cmd, vals in commands:
        if cmd == "Z":
            parts.append("Z")
            continue
        nums = []
        for idx, val in enumerate(vals):
            nums.append(fmt(val * scale + (tx if idx % 2 == 0 else ty), precision))
        parts.append(cmd + nums[0] + (" " + " ".join(nums[1:]) if len(nums) > 1 else ""))
    return " ".join(parts)


def normalize(payload: dict[str, Any]) -> dict[str, Any]:
    path = payload["path"]
    if not isinstance(path, str):
        raise ValueError("path must be a string")
    viewport = payload.get("viewport", {}) or {}
    width = float(viewport.get("width", 1))
    height = float(viewport.get("height", 1))
    padding = float(payload.get("padding", 0))
    precision = int(payload.get("precision", 3))
    if width < 0 or height < 0 or padding < 0 or precision < 0:
        raise ValueError("bad viewport")
    commands, pts = absolute(parse_path(path))
    if not pts:
        raise ValueError("no geometry")
    xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
    min_x, max_x, min_y, max_y = min(xs), max(xs), min(ys), max(ys)
    bw, bh = max_x - min_x, max_y - min_y
    avail_w = max(0.0, width - 2 * padding)
    avail_h = max(0.0, height - 2 * padding)
    if bw == 0 and bh == 0:
        scale = 1.0
    elif bw == 0:
        scale = avail_h / bh if bh else 1.0
    elif bh == 0:
        scale = avail_w / bw if bw else 1.0
    else:
        scale = min(avail_w / bw, avail_h / bh)
    tx = padding + (avail_w - bw * scale) / 2 - min_x * scale
    ty = padding + (avail_h - bh * scale) / 2 - min_y * scale
    return {
        "bounds": {
            "min_x": rnd(min_x, precision), "min_y": rnd(min_y, precision),
            "max_x": rnd(max_x, precision), "max_y": rnd(max_y, precision),
            "width": rnd(bw, precision), "height": rnd(bh, precision),
        },
        "normalized_path": transform_path(commands, scale, tx, ty, precision),
        "scale": rnd(scale, precision),
        "translate": {"x": rnd(tx, precision), "y": rnd(ty, precision)},
        "commands": len(commands),
    }


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 2:
        return 2
    try:
        with open(args[0], encoding="utf-8") as handle:
            payload = json.load(handle)
        if not isinstance(payload, dict):
            raise ValueError("payload must be object")
        report = normalize(payload)
    except Exception:
        return 2
    with open(args[1], "w", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2, sort_keys=True)
        handle.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
PYCODE
