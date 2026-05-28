# harbor-task notarized-bundle-proof-validator
#!/usr/bin/env bash
set -euo pipefail

script_dir="$(cd "$(dirname "$0")" && pwd)"
task_root=""
for candidate in "$PWD" "$script_dir/.." "/workspace" "/app" "/task"; do
  if [ -f "$candidate/bundleproof/validate.py" ]; then
    task_root="$(cd "$candidate" && pwd)"
    break
  fi
done
if [ -z "$task_root" ]; then
  echo "could not locate task root containing bundleproof/validate.py" >&2
  exit 1
fi

cd "$task_root"
cat > bundleproof/validate.py <<'PYCODE'
from __future__ import annotations

import json
import sys

import hashlib


def _h_leaf(index, data):
    return hashlib.sha256(f"L:{index}:".encode() + str(data).encode()).hexdigest()


def _h_node(left, right):
    return hashlib.sha256(("N:" + left + ":" + right).encode()).hexdigest()


def solve_payload(payload: dict) -> dict:
    leaves = {int(leaf["index"]): str(leaf.get("data", "")) for leaf in payload.get("leaves", [])}
    proofs = payload.get("proofs", [])
    wanted = payload.get("range", [0, -1])
    errors = []
    items = []
    verified = 0

    for pos, proof in enumerate(proofs):
        target = int(proof.get("target", -1))
        path = f"proofs[{pos}]"
        if target not in leaves:
            errors.append({"code": "missing_leaf", "path": path, "detail": str(target)})
            items.append({"target": target, "verified": False, "root": str(proof.get("root", ""))})
            continue
        cur = _h_leaf(target, leaves[target])
        bad = False
        for spos, sib in enumerate(proof.get("siblings", [])):
            side = sib.get("side")
            digest = str(sib.get("hash", ""))
            if side == "left":
                cur = _h_node(digest, cur)
            elif side == "right":
                cur = _h_node(cur, digest)
            else:
                errors.append({"code": "bad_sibling_side", "path": f"{path}.siblings[{spos}]", "detail": str(side)})
                bad = True
                break
        ok = (not bad) and cur == str(proof.get("root", ""))
        if ok:
            verified += 1
        else:
            errors.append({"code": "root_mismatch", "path": path, "detail": str(target)})
        items.append({"target": target, "verified": ok, "root": str(proof.get("root", ""))})

    start, end = int(wanted[0]), int(wanted[1])
    gaps = [idx for idx in range(start, end + 1) if idx not in leaves]
    for idx in gaps:
        errors.append({"code": "range_gap", "path": "range", "detail": str(idx)})
    summary = {"verified_count": verified, "failed_count": len(proofs) - verified, "gap_count": len(gaps), "leaf_count": len(leaves)}
    return {"valid": not errors, "summary": summary, "items": sorted(items, key=lambda i: i["target"]), "errors": errors}


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 2:
        print("usage: python -m bundleproof.validate INPUT.json OUTPUT.json", file=sys.stderr)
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
