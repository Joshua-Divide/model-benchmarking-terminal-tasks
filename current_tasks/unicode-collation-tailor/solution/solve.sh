#!/usr/bin/env bash
# harbor-task unicode-collation-tailor
set -euo pipefail

script_dir="$(cd "$(dirname "$0")" && pwd)"
task_root=""
for candidate in "$PWD" "$script_dir/.." "/workspace" "/app" "/task"; do
  if [ -f "$candidate/ucollate/tailor.py" ]; then
    task_root="$(cd "$candidate" && pwd)"
    break
  fi
done
if [ -z "$task_root" ]; then
  echo "could not locate task root containing ucollate/tailor.py" >&2
  exit 1
fi

cd "$task_root"
cat > ucollate/tailor.py <<'PYCODE'
from __future__ import annotations

import json
import sys
import unicodedata
from functools import cmp_to_key
from typing import Any


def _nfd_parts(text: str) -> tuple[str, list[int]]:
    decomposed = unicodedata.normalize("NFD", text)
    base = []
    marks = []
    for ch in decomposed:
        if unicodedata.combining(ch):
            marks.append(ord(ch))
        else:
            base.append(ch)
    return "".join(base), marks


def _case_weight(ch: str, mode: str) -> int | None:
    if mode == "off" or not ch.isalpha() or ch.lower() == ch.upper():
        return None
    is_upper = ch == ch.upper() and ch != ch.lower()
    if mode == "upper":
        return 0 if is_upper else 1
    return 1 if is_upper else 0


def _scan(text: str, rules: dict[str, Any]) -> list[tuple[str, str]]:
    contractions = {str(k): str(v) for k, v in (rules.get("contractions") or {}).items()}
    expansions = {str(k): [str(x) for x in v] for k, v in (rules.get("expansions") or {}).items()}
    ignored = {str(x) for x in (rules.get("ignore") or [])}
    sources = sorted(contractions, key=len, reverse=True)
    units: list[tuple[str, str]] = []
    i = 0
    while i < len(text):
        matched = None
        for source in sources:
            if text.startswith(source, i):
                matched = source
                break
        if matched is not None:
            if matched not in ignored:
                units.append((contractions[matched], matched))
            i += len(matched)
            continue
        ch = text[i]
        i += 1
        if ch in ignored:
            continue
        if ch in expansions:
            for element in expansions[ch]:
                units.append((element, ch))
        else:
            base, marks = _nfd_parts(ch)
            units.append((base.lower() if len(base) == 1 else base, ch))
            for mark in marks:
                units.append(("", chr(mark)))
    return units


def make_key(text: str, rules: dict[str, Any]) -> dict[str, list[int]]:
    order = {str(element): i + 1 for i, element in enumerate(rules.get("base_order") or [])}
    unknown_base = len(order) + 1000
    case_mode = str(rules.get("case_first", "off"))
    if case_mode not in {"lower", "upper", "off"}:
        case_mode = "off"
    primary: list[int] = []
    secondary: list[int] = []
    tertiary: list[int] = []
    for element, source in _scan(text, rules):
        base, marks = _nfd_parts(source)
        if element:
            primary.append(order.get(element, unknown_base + min(ord(c) for c in element)))
        secondary.extend(marks)
        for ch in base:
            weight = _case_weight(ch, case_mode)
            if weight is not None:
                tertiary.append(weight)
    return {"primary": primary, "secondary": secondary, "tertiary": tertiary}


def _cmp_key(left: tuple[dict[str, list[int]], str], right: tuple[dict[str, list[int]], str]) -> int:
    lk, lt = left
    rk, rt = right
    ltuple = (lk["primary"], lk["secondary"], lk["tertiary"], lt)
    rtuple = (rk["primary"], rk["secondary"], rk["tertiary"], rt)
    return (ltuple > rtuple) - (ltuple < rtuple)


def collate(payload: dict[str, Any]) -> dict[str, Any]:
    rules = payload.get("rules") or {}
    items = payload.get("items") or []
    comparisons = payload.get("comparisons") or []
    errors: list[dict[str, str]] = []
    keys: dict[str, dict[str, list[int]]] = {}
    valid_items: list[str] = []
    for index, item in enumerate(items):
        if not isinstance(item, str):
            errors.append({"id": str(index), "kind": "invalid_item", "detail": "item is not a string"})
            continue
        valid_items.append(item)
        keys[item] = make_key(item, rules)
    sorted_items = sorted(valid_items, key=cmp_to_key(lambda a, b: _cmp_key((keys[a], a), (keys[b], b))))
    comparison_out: list[dict[str, int | str]] = []
    for index, record in enumerate(comparisons):
        if not isinstance(record, dict) or not isinstance(record.get("left"), str) or not isinstance(record.get("right"), str):
            errors.append({"id": str(record.get("id", index)) if isinstance(record, dict) else str(index), "kind": "invalid_comparison", "detail": "comparison requires left and right strings"})
            continue
        cid = str(record.get("id", index))
        left = record["left"]
        right = record["right"]
        lk = make_key(left, rules)
        rk = make_key(right, rules)
        sign = _cmp_key((lk, left), (rk, right))
        comparison_out.append({"id": cid, "sign": sign})
        keys.setdefault(left, lk)
        keys.setdefault(right, rk)
    return {"sorted": sorted_items, "keys": keys, "comparisons": comparison_out, "errors": errors, "valid": not errors}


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
        json.dump(collate(payload), handle, indent=2, sort_keys=True)
        handle.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
PYCODE
