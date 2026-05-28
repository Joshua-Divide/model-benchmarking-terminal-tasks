#!/usr/bin/env bash
# harbor-task smtp-loop-detector
set -euo pipefail

script_dir="$(cd "$(dirname "$0")" && pwd)"
task_root=""
for candidate in "$PWD" "$script_dir/.." "/workspace" "/app" "/task"; do
  if [ -f "$candidate/smtploop/scan.py" ]; then
    task_root="$(cd "$candidate" && pwd)"
    break
  fi
done
if [ -z "$task_root" ]; then
  echo "could not locate task root containing smtploop/scan.py" >&2
  exit 1
fi

cd "$task_root"
cat > smtploop/scan.py <<'PYCODE'
from __future__ import annotations

import json
import sys
from typing import Any


def domain_of(addr: str) -> str:
    if "@" in addr:
        return addr.split("@", 1)[1]
    return ""


def expand_aliases(start: str, aliases: dict[str, list[str]]) -> tuple[list[str] | None, str | None]:
    # Returns (terminals_sorted, error_kind)
    visited: set[str] = set()
    terminals: set[str] = set()
    stack = [start]
    while stack:
        addr = stack.pop()
        if addr in visited:
            return None, "alias_cycle"
        visited.add(addr)
        if addr in aliases:
            for nxt in aliases[addr]:
                if nxt in visited and nxt in aliases:
                    return None, "alias_cycle"
                if nxt in aliases:
                    stack.append(nxt)
                else:
                    terminals.add(nxt)
        else:
            terminals.add(addr)
    return sorted(terminals), None


def scan(payload: dict[str, Any]) -> dict[str, Any]:
    messages = payload.get("messages", []) or []
    mx_table = payload.get("mx_table", {}) or {}
    aliases = payload.get("aliases", {}) or {}
    hop_max = int(payload.get("hop_max", 25))

    errors: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for m in messages:
        if m["id"] in seen_ids:
            errors.append({"kind": "duplicate_message_id", "detail": m["id"]})
        seen_ids.add(m["id"])

    verdicts: list[dict[str, Any]] = []

    for m in messages:
        mid = m["id"]
        chain = m.get("received_chain", []) or []
        status = "ok"
        # 1) hop_limit
        if len(chain) > hop_max:
            status = "hop_limit_exceeded"
        # 2) host_loop
        if status == "ok":
            seen_hosts = set()
            for hop in chain:
                if hop["by"] in seen_hosts:
                    status = "host_loop"
                    break
                seen_hosts.add(hop["by"])
        # 3) self_relay
        if status == "ok":
            for hop in chain:
                if hop["by"] == hop["from_host"]:
                    status = "self_relay"
                    break
        # 4) chain_break
        if status == "ok":
            for i in range(1, len(chain)):
                if chain[i]["from_host"] != chain[i - 1]["by"]:
                    status = "chain_break"
                    break
        # 5) unknown_mx
        if status == "ok":
            recipient_domain = domain_of(m["to"])
            if recipient_domain not in mx_table:
                status = "unknown_mx"
        # 6) alias_cycle
        finals: list[str] = []
        if status == "ok":
            terminals, err = expand_aliases(m["to"], aliases)
            if err:
                status = err
            else:
                finals = terminals or []
        verdicts.append({"id": mid, "status": status, "final_recipients": finals if status == "ok" else []})

    verdicts.sort(key=lambda v: v["id"])
    return {
        "verdicts": verdicts,
        "errors": errors,
        "valid": not errors,
    }


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 2:
        print("usage: python -m smtploop.scan INPUT.json OUTPUT.json", file=sys.stderr)
        return 2
    try:
        with open(args[0], encoding="utf-8") as h:
            payload = json.load(h)
        out = scan(payload)
    except (ValueError, KeyError, TypeError) as exc:
        print(f"scan error: {exc}", file=sys.stderr)
        return 2
    with open(args[1], "w", encoding="utf-8") as h:
        json.dump(out, h, indent=2, sort_keys=True)
        h.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
PYCODE
