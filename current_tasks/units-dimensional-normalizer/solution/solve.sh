#!/usr/bin/env bash
# harbor-task units-dimensional-normalizer
set -euo pipefail

script_dir="$(cd "$(dirname "$0")" && pwd)"
task_root=""
for candidate in "$PWD" "$script_dir/.." "/workspace" "/app" "/task"; do
  if [ -f "$candidate/unitnorm/normalize.py" ]; then
    task_root="$(cd "$candidate" && pwd)"
    break
  fi
done
if [ -z "$task_root" ]; then
  echo "could not locate task root containing unitnorm/normalize.py" >&2
  exit 1
fi

cd "$task_root"
cat > unitnorm/normalize.py <<'PYCODE'
from __future__ import annotations

import json
import math
import re
import sys
from dataclasses import dataclass
from typing import Any

ORDER = ["M", "L", "T", "I", "Theta", "N", "J"]
SYMBOLS = {"M": "kg", "L": "m", "T": "s", "I": "A", "Theta": "K", "N": "mol", "J": "cd"}
PREFIXES = {"n": 1e-9, "u": 1e-6, "m": 1e-3, "c": 1e-2, "k": 1e3, "M": 1e6, "G": 1e9}
AFFINE = {"degC", "degF"}


class UnitError(Exception):
    def __init__(self, kind: str, detail: str):
        super().__init__(detail)
        self.kind = kind
        self.detail = detail


@dataclass
class Unit:
    factor: float
    dim: dict[str, int]


CATALOG: dict[str, Unit] = {
    "1": Unit(1.0, {}),
    "m": Unit(1.0, {"L": 1}),
    "kg": Unit(1.0, {"M": 1}),
    "g": Unit(0.001, {"M": 1}),
    "s": Unit(1.0, {"T": 1}),
    "A": Unit(1.0, {"I": 1}),
    "K": Unit(1.0, {"Theta": 1}),
    "mol": Unit(1.0, {"N": 1}),
    "cd": Unit(1.0, {"J": 1}),
    "rad": Unit(1.0, {}),
    "min": Unit(60.0, {"T": 1}),
    "h": Unit(3600.0, {"T": 1}),
    "L": Unit(0.001, {"L": 3}),
    "Hz": Unit(1.0, {"T": -1}),
    "N": Unit(1.0, {"M": 1, "L": 1, "T": -2}),
    "Pa": Unit(1.0, {"M": 1, "L": -1, "T": -2}),
    "J": Unit(1.0, {"M": 1, "L": 2, "T": -2}),
    "W": Unit(1.0, {"M": 1, "L": 2, "T": -3}),
    "C": Unit(1.0, {"T": 1, "I": 1}),
    "V": Unit(1.0, {"M": 1, "L": 2, "T": -3, "I": -1}),
    "ohm": Unit(1.0, {"M": 1, "L": 2, "T": -3, "I": -2}),
    "S": Unit(1.0, {"M": -1, "L": -2, "T": 3, "I": 2}),
    "F": Unit(1.0, {"M": -1, "L": -2, "T": 4, "I": 2}),
    "T": Unit(1.0, {"M": 1, "T": -2, "I": -1}),
    "Wb": Unit(1.0, {"M": 1, "L": 2, "T": -2, "I": -1}),
}


def combine(a: Unit, b: Unit, sign: int = 1) -> Unit:
    dim = dict(a.dim)
    for key, value in b.dim.items():
        dim[key] = dim.get(key, 0) + sign * value
        if dim[key] == 0:
            del dim[key]
    return Unit(a.factor * (b.factor ** sign), dim)


def power(unit: Unit, exponent: int) -> Unit:
    return Unit(unit.factor ** exponent, {key: value * exponent for key, value in unit.dim.items() if value * exponent})


def unit_for(symbol: str) -> Unit:
    if symbol in AFFINE:
        raise UnitError("affine_unit", f"{symbol} is affine")
    if symbol in CATALOG:
        return CATALOG[symbol]
    for prefix, factor in sorted(PREFIXES.items(), key=lambda item: len(item[0]), reverse=True):
        if symbol.startswith(prefix) and symbol[len(prefix):] in CATALOG and symbol[len(prefix):] not in {"kg", "1"}:
            base = CATALOG[symbol[len(prefix):]]
            return Unit(factor * base.factor, dict(base.dim))
    raise UnitError("unknown_unit", symbol)


TOKEN_RE = re.compile(r"[A-Za-z]+|[-+]?\d+|[()* /^]")


class Parser:
    def __init__(self, text: str):
        compact = re.sub(r"\s+", "*", text.strip())
        self.tokens = re.findall(r"[A-Za-z]+|[-+]?\d+|[()* /^]", compact)
        self.tokens = [t for t in self.tokens if t != " "]
        if "".join(self.tokens) != compact:
            raise UnitError("invalid_syntax", text)
        self.i = 0

    def peek(self) -> str | None:
        return self.tokens[self.i] if self.i < len(self.tokens) else None

    def take(self) -> str:
        tok = self.peek()
        if tok is None:
            raise UnitError("invalid_syntax", "unexpected end")
        self.i += 1
        return tok

    def parse(self) -> Unit:
        if not self.tokens:
            raise UnitError("invalid_syntax", "empty expression")
        out = self.expr()
        if self.peek() is not None:
            raise UnitError("invalid_syntax", "trailing token")
        return out

    def expr(self) -> Unit:
        out = self.factor()
        while self.peek() in {"*", "/"}:
            op = self.take()
            rhs = self.factor()
            out = combine(out, rhs, -1 if op == "/" else 1)
        return out

    def factor(self) -> Unit:
        tok = self.peek()
        if tok == "(":
            self.take()
            out = self.expr()
            if self.take() != ")":
                raise UnitError("invalid_syntax", "missing close parenthesis")
        elif tok and re.fullmatch(r"[A-Za-z]+", tok):
            out = unit_for(self.take())
        else:
            raise UnitError("invalid_syntax", "expected unit")
        if self.peek() == "^":
            self.take()
            exp = self.take()
            if not re.fullmatch(r"[-+]?\d+", exp):
                raise UnitError("invalid_syntax", "bad exponent")
            out = power(out, int(exp))
        return out


def parse_unit(text: str) -> Unit:
    return Parser(text).parse()


def clean_float(value: float) -> float:
    rounded = round(value, 12)
    if math.isclose(rounded, round(rounded), rel_tol=0, abs_tol=1e-12):
        return float(round(rounded))
    return rounded


def canonical(dim: dict[str, int]) -> str:
    parts = []
    for key in ORDER:
        exp = dim.get(key, 0)
        if exp:
            symbol = SYMBOLS[key]
            parts.append(symbol if exp == 1 else f"{symbol}^{exp}")
    return "*".join(parts) if parts else "1"


def normalize(payload: dict[str, Any]) -> dict[str, Any]:
    quantities = []
    comparisons = []
    errors: list[dict[str, str]] = []
    for index, record in enumerate(payload.get("quantities") or []):
        rid = str(record.get("id", index)) if isinstance(record, dict) else str(index)
        try:
            if not isinstance(record, dict) or not isinstance(record.get("unit"), str) or not isinstance(record.get("value"), (int, float)):
                raise UnitError("invalid_quantity", "quantity requires value and unit")
            unit = parse_unit(record["unit"])
            quantities.append({
                "id": rid,
                "unit": record["unit"],
                "factor": clean_float(unit.factor),
                "si_value": clean_float(record["value"] * unit.factor),
                "dimension": dict(unit.dim),
                "canonical": canonical(unit.dim),
            })
        except UnitError as exc:
            errors.append({"id": rid, "kind": exc.kind, "detail": exc.detail})
    for index, record in enumerate(payload.get("comparisons") or []):
        rid = str(record.get("id", index)) if isinstance(record, dict) else str(index)
        try:
            if not isinstance(record, dict) or not isinstance(record.get("left"), str) or not isinstance(record.get("right"), str):
                raise UnitError("invalid_quantity", "comparison requires left and right")
            left = parse_unit(record["left"])
            right = parse_unit(record["right"])
            compatible = left.dim == right.dim
            comparisons.append({"id": rid, "compatible": compatible, "factor_ratio": clean_float(left.factor / right.factor) if compatible else None})
        except UnitError as exc:
            errors.append({"id": rid, "kind": exc.kind, "detail": exc.detail})
    return {"quantities": quantities, "comparisons": comparisons, "errors": errors, "valid": not errors}


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 2:
        return 2
    try:
        with open(args[0], encoding="utf-8") as handle:
            payload = json.load(handle)
    except (OSError, json.JSONDecodeError):
        return 2
    with open(args[1], "w", encoding="utf-8") as handle:
        json.dump(normalize(payload), handle, indent=2, sort_keys=True)
        handle.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
PYCODE
