# harbor-task wasm-control-flow-stack-verifier
#!/usr/bin/env bash
set -euo pipefail

script_dir="$(cd "$(dirname "$0")" && pwd)"
task_root=""
for candidate in "$PWD" "$script_dir/.." "/workspace" "/app" "/task"; do
  if [ -f "$candidate/wasmstack/verify.py" ]; then
    task_root="$(cd "$candidate" && pwd)"
    break
  fi
done
if [ -z "$task_root" ]; then
  echo "could not locate task root containing wasmstack/verify.py" >&2
  exit 1
fi

cd "$task_root"
cat > wasmstack/verify.py <<'PYCODE'
from __future__ import annotations

import json
import sys

def solve_payload(payload: dict) -> dict:
    stack = []
    blocks = []
    max_height = 0
    errors = []

    def err(code, path, detail):
        errors.append({"code": code, "path": path, "detail": detail})

    def pop_type(expected, path):
        if not stack:
            err("stack_underflow", path, expected)
            return None
        got = stack.pop()
        if expected != "*" and got != expected:
            err("type_mismatch", path, f"expected {expected}, got {got}")
        return got

    for pc, ins in enumerate(payload.get("instructions", [])):
        op = ins.get("op")
        path = f"instructions[{pc}]"
        if op == "const":
            stack.append(str(ins.get("type", "i32")))
        elif op == "drop":
            pop_type("*", path)
        elif op == "dup":
            if not stack:
                err("stack_underflow", path, "dup")
            else:
                stack.append(stack[-1])
        elif op == "swap":
            if len(stack) < 2:
                err("stack_underflow", path, "swap")
            else:
                stack[-1], stack[-2] = stack[-2], stack[-1]
        elif op == "add":
            typ = str(ins.get("type", "i32"))
            pop_type(typ, path)
            pop_type(typ, path)
            stack.append(typ)
        elif op == "select":
            pop_type("i32", path)
            right = pop_type("*", path)
            left = pop_type("*", path)
            if left is not None and right is not None:
                if left != right:
                    err("type_mismatch", path, f"select {left}/{right}")
                stack.append(left)
        elif op == "call":
            params = list(ins.get("params", []))
            for typ in reversed(params):
                pop_type(str(typ), path)
            for typ in ins.get("results", []):
                stack.append(str(typ))
        elif op == "block":
            blocks.append({"height": len(stack), "result": ins.get("result")})
        elif op == "br_if":
            pop_type("i32", path)
            depth = int(ins.get("depth", 0))
            if depth >= len(blocks):
                err("bad_label", path, str(depth))
            else:
                result = blocks[-1 - depth].get("result")
                if result is not None and (not stack or stack[-1] != result):
                    err("type_mismatch", path, f"branch needs {result}")
        elif op == "end":
            if not blocks:
                err("bad_label", path, "end")
            else:
                block = blocks.pop()
                result = block.get("result")
                height = int(block["height"])
                keep = []
                if result is not None:
                    if not stack or stack[-1] != result:
                        err("type_mismatch", path, f"block result {result}")
                    elif len(stack) > height:
                        keep = [stack[-1]]
                stack[:] = stack[:height] + keep
        else:
            err("unknown_op", path, str(op))
        max_height = max(max_height, len(stack))

    for idx, _ in enumerate(blocks):
        err("unclosed_block", f"blocks[{idx}]", "missing end")
    items = [{"position": idx, "type": typ} for idx, typ in enumerate(stack)]
    summary = {"max_height": max_height, "final_height": len(stack), "error_count": len(errors)}
    return {"valid": not errors, "summary": summary, "items": items, "errors": errors}


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 2:
        print("usage: python -m wasmstack.verify INPUT.json OUTPUT.json", file=sys.stderr)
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
