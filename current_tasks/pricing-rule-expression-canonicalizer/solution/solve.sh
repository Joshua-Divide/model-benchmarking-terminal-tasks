# harbor-task pricing-rule-expression-canonicalizer
#!/usr/bin/env bash
set -euo pipefail

script_dir="$(cd "$(dirname "$0")" && pwd)"
task_root=""
for candidate in "$PWD" "$script_dir/.." "/workspace" "/app" "/task"; do
  if [ -f "$candidate/pricingexpr/canonicalize.py" ]; then
    task_root="$(cd "$candidate" && pwd)"
    break
  fi
done
if [ -z "$task_root" ]; then
  echo "could not locate task root containing pricingexpr/canonicalize.py" >&2
  exit 1
fi

cd "$task_root"
cat > pricingexpr/canonicalize.py <<'PYCODE'
from __future__ import annotations

import json
import sys

def _split_args(text):
    args = []
    cur = []
    depth = 0
    i = 0
    while i < len(text):
        ch = text[i]
        if ch == "$" and i + 1 < len(text) and text[i + 1] == "<":
            depth += 1
            cur.append(ch)
        elif ch == ">" and depth:
            depth -= 1
            cur.append(ch)
        elif ch == "," and depth == 0:
            args.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
        i += 1
    args.append("".join(cur))
    return args


def solve_payload(payload: dict) -> dict:
    ctx = payload.get("context", {}) or {}
    vars_ = {str(k): str(v) for k, v in (ctx.get("vars", {}) or {}).items()}
    env = {str(k): str(v) for k, v in (ctx.get("env", {}) or {}).items()}
    errors = []

    def truth(value):
        return "" if value in {"", "0", "FALSE", "False", "false", "OFF", "NO"} else "1"

    def eval_expr(text, path):
        text = str(text)
        if not (text.startswith("$<") and text.endswith(">")):
            return text
        body = text[2:-1]
        if ":" in body:
            op, rest = body.split(":", 1)
            args = _split_args(rest)
        else:
            op, args = body, []
        vals = [eval_expr(arg, path) for arg in args]
        if op == "BOOL" and len(vals) == 1:
            return truth(vals[0])
        if op == "NOT" and len(vals) == 1:
            return "" if truth(vals[0]) else "1"
        if op == "AND":
            return "1" if all(truth(v) for v in vals) else ""
        if op == "OR":
            return "1" if any(truth(v) for v in vals) else ""
        if op == "IF" and len(vals) == 3:
            return vals[1] if truth(vals[0]) else vals[2]
        if op == "STREQUAL" and len(vals) == 2:
            return "1" if vals[0] == vals[1] else ""
        if op == "IN_LIST" and len(vals) == 2:
            return "1" if vals[0] in [x for x in vals[1].split(";") if x] else ""
        if op == "LOWER_CASE" and len(vals) == 1:
            return vals[0].lower()
        if op == "JOIN" and len(vals) >= 2:
            return vals[0].join(vals[1:])
        if op == "VAR" and len(vals) == 1:
            return vars_.get(vals[0], "")
        if op == "ENV" and len(vals) == 1:
            return env.get(vals[0], "")
        errors.append({"code": "bad_expression", "path": path, "detail": op})
        return ""

    items = []
    truthy = 0
    for idx, expr in enumerate(payload.get("expressions", [])):
        value = eval_expr(expr, f"expressions[{idx}]")
        if truth(value):
            truthy += 1
        items.append({"index": idx, "input": str(expr), "value": value})
    summary = {"expanded_count": len(items), "truthy_count": truthy, "error_count": len(errors)}
    return {"valid": not errors, "summary": summary, "items": items, "errors": errors}


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 2:
        print("usage: python -m pricingexpr.canonicalize INPUT.json OUTPUT.json", file=sys.stderr)
        return 2
    try:
        with open(args[0], encoding="utf-8") as handle:
            payload = json.load(handle)
        if not isinstance(payload, dict):
            raise ValueError("top-level JSON value must be an object")
        output = solve_payload(payload)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"input error: {exc}", file=sys.stderr)
        return 2
    with open(args[1], "w", encoding="utf-8") as handle:
        json.dump(output, handle, indent=2, sort_keys=True)
        handle.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
PYCODE
