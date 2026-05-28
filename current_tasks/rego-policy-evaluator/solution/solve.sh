#!/usr/bin/env bash
# harbor-task rego-policy-evaluator
set -euo pipefail

script_dir="$(cd "$(dirname "$0")" && pwd)"
task_root=""
for candidate in "$PWD" "$script_dir/.." "/workspace" "/app" "/task"; do
  if [ -f "$candidate/regopol/eval.py" ]; then
    task_root="$(cd "$candidate" && pwd)"
    break
  fi
done
if [ -z "$task_root" ]; then
  echo "could not locate task root containing regopol/eval.py" >&2
  exit 1
fi

cd "$task_root"
cat > regopol/eval.py <<'PYCODE'
from __future__ import annotations

import json
import re
import sys
from typing import Any

_UNDEFINED = object()


def resolve(path: str, root_input: Any, root_data: Any):
    parts = path.split(".")
    if not parts:
        return _UNDEFINED
    if parts[0] == "input":
        cur = root_input
    elif parts[0] == "data":
        cur = root_data
    else:
        return _UNDEFINED
    for seg in parts[1:]:
        if isinstance(cur, dict) and seg in cur:
            cur = cur[seg]
        else:
            return _UNDEFINED
    return cur


def eval_condition(cond: dict, root_input: Any, root_data: Any, errors: list[dict]) -> bool:
    op = cond.get("op")
    if op == "equals":
        v = resolve(cond["lhs_path"], root_input, root_data)
        return v is not _UNDEFINED and v == cond["rhs_literal"]
    if op == "not_equals":
        v = resolve(cond["lhs_path"], root_input, root_data)
        return v is not _UNDEFINED and v != cond["rhs_literal"]
    if op == "exists":
        return resolve(cond["path"], root_input, root_data) is not _UNDEFINED
    if op == "missing":
        return resolve(cond["path"], root_input, root_data) is _UNDEFINED
    if op == "in_set":
        v = resolve(cond["value_path"], root_input, root_data)
        return v is not _UNDEFINED and v in (cond.get("set_literal") or [])
    if op == "greater_than":
        v = resolve(cond["lhs_path"], root_input, root_data)
        if v is _UNDEFINED:
            return False
        try:
            return float(v) > float(cond["rhs_literal"])
        except (TypeError, ValueError):
            return False
    if op == "regex_match":
        v = resolve(cond["path"], root_input, root_data)
        if v is _UNDEFINED or not isinstance(v, str):
            return False
        try:
            return re.search(cond["pattern"], v) is not None
        except re.error:
            errors.append({"kind": "invalid_op", "detail": f"bad regex: {cond['pattern']}"})
            return False
    errors.append({"kind": "invalid_op", "detail": str(op)})
    return False


def evaluate(payload: dict) -> dict:
    root_input = payload.get("input", {}) or {}
    root_data = payload.get("data", {}) or {}
    rules = payload.get("rules", []) or []
    errors: list[dict] = []

    # Group by name; detect kind_collision
    by_name: dict[str, list[dict]] = {}
    for r in rules:
        by_name.setdefault(r["name"], []).append(r)

    evaluations: dict[str, Any] = {}
    for name, group in by_name.items():
        kinds = {r.get("kind") for r in group}
        if len(kinds) > 1:
            errors.append({"kind": "kind_collision", "detail": name})
            continue
        kind = kinds.pop()
        if kind == "boolean":
            fired_any = False
            for r in group:
                conditions = r.get("body", []) or []
                if all(eval_condition(c, root_input, root_data, errors) for c in conditions):
                    fired_any = True
                    break
            if fired_any:
                evaluations[name] = True
            else:
                # Use default of first rule
                default = group[0].get("default", False)
                evaluations[name] = bool(default)
        elif kind == "partial_set":
            collected: list[Any] = []
            for r in group:
                conditions = r.get("body", []) or []
                if all(eval_condition(c, root_input, root_data, errors) for c in conditions):
                    v = resolve(r["value_path"], root_input, root_data)
                    if v is not _UNDEFINED:
                        collected.append(v)
            # Dedupe preserving comparable order — sort by repr to be deterministic
            seen = []
            for item in collected:
                if item not in seen:
                    seen.append(item)
            try:
                seen.sort()
            except TypeError:
                seen.sort(key=repr)
            evaluations[name] = seen
        else:
            errors.append({"kind": "invalid_op", "detail": f"unknown rule kind: {kind}"})

    return {
        "evaluations": evaluations,
        "errors": errors,
        "valid": not errors,
    }


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 2:
        print("usage: python -m regopol.eval INPUT.json OUTPUT.json", file=sys.stderr)
        return 2
    try:
        with open(args[0], encoding="utf-8") as h:
            payload = json.load(h)
        out = evaluate(payload)
    except (ValueError, KeyError, TypeError) as exc:
        print(f"eval error: {exc}", file=sys.stderr)
        return 2
    with open(args[1], "w", encoding="utf-8") as h:
        json.dump(out, h, indent=2, sort_keys=True)
        h.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
PYCODE
