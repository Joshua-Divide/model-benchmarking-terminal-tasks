#!/usr/bin/env bash
# harbor-task kerberos-ticket-auditor
set -euo pipefail

script_dir="$(cd "$(dirname "$0")" && pwd)"
task_root=""
for candidate in "$PWD" "$script_dir/.." "/workspace" "/app" "/task"; do
  if [ -f "$candidate/krbcheck/audit.py" ]; then
    task_root="$(cd "$candidate" && pwd)"
    break
  fi
done
if [ -z "$task_root" ]; then
  echo "could not locate task root containing krbcheck/audit.py" >&2
  exit 1
fi

cd "$task_root"
cat > krbcheck/audit.py <<'PYCODE'
from __future__ import annotations

import json
import sys
from typing import Any


def audit(payload: dict[str, Any]) -> dict[str, Any]:
    principals = set(payload.get("principals", []) or [])
    kdc = payload["kdc"]
    tickets = payload.get("tickets", []) or []

    by_id: dict[str, dict[str, Any]] = {t["id"]: t for t in tickets}
    first_pac_for_client: dict[str, list[str]] = {}

    errors: list[dict[str, Any]] = []
    valid_ids: list[str] = []

    def check(t: dict[str, Any]) -> tuple[str, str] | None:
        client = t["client"]
        server = t["server"]
        if client not in principals or server not in principals:
            return ("unknown_principal", f"{client} or {server} not in principals")
        if abs(int(t["issued_at"]) - int(kdc["clock_now"])) > int(kdc["max_skew_sec"]):
            return ("clock_skew", f"abs({t['issued_at']}-{kdc['clock_now']})>{kdc['max_skew_sec']}")
        if int(t["endtime"]) - int(t["starttime"]) > int(kdc["ticket_lifetime_max"]):
            return ("lifetime_exceeded", f"{t['endtime']}-{t['starttime']}>{kdc['ticket_lifetime_max']}")
        if int(t["renew_till"]) < int(t["endtime"]):
            return ("renew_window_invalid", f"renew_till={t['renew_till']}<endtime={t['endtime']}")
        if t["enctype"] not in kdc["supported_enctypes"]:
            return ("unsupported_enctype", t["enctype"])
        kind = t["kind"]
        if kind == "TGT":
            realm = client.split("@", 1)[1] if "@" in client else ""
            expected = f"krbtgt/{realm}@{realm}"
            if server != expected:
                return ("tgt_server_wrong", f"expected {expected} got {server}")
        if kind == "S4U2Self":
            if "forwardable" not in t.get("flags", []):
                return ("s4u2self_not_forwardable", t["id"])
            if t.get("delegated_for") != client:
                return ("s4u2self_delegate_mismatch", f"{t.get('delegated_for')} != {client}")
        if kind == "S4U2Proxy":
            ev_id = t.get("evidence_ticket")
            if ev_id is None or ev_id not in by_id:
                return ("s4u2proxy_no_evidence", str(ev_id))
            ev = by_id[ev_id]
            if ev["kind"] != "S4U2Self":
                return ("s4u2proxy_evidence_wrong_kind", f"{ev_id} is {ev['kind']}")
            if ev["client"] != client:
                return ("s4u2proxy_evidence_client_mismatch", f"{ev['client']} != {client}")
            if "forwardable" not in t.get("flags", []):
                return ("s4u2proxy_not_forwardable", t["id"])
        # PAC SID check
        baseline = first_pac_for_client.get(client)
        if baseline is None:
            first_pac_for_client[client] = list(t.get("pac_sids", []))
        else:
            if list(t.get("pac_sids", [])) != baseline:
                return ("pac_sid_mismatch", f"client {client}")
        return None

    for t in tickets:
        result = check(t)
        if result is None:
            valid_ids.append(t["id"])
        else:
            kind, detail = result
            errors.append({"ticket": t["id"], "kind": kind, "detail": detail})

    return {
        "valid_tickets": valid_ids,
        "errors": errors,
        "valid": not errors,
    }


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 2:
        print("usage: python -m krbcheck.audit INPUT.json OUTPUT.json", file=sys.stderr)
        return 2
    try:
        with open(args[0], encoding="utf-8") as h:
            payload = json.load(h)
        out = audit(payload)
    except (ValueError, KeyError, TypeError) as exc:
        print(f"audit error: {exc}", file=sys.stderr)
        return 2
    with open(args[1], "w", encoding="utf-8") as h:
        json.dump(out, h, indent=2, sort_keys=True)
        h.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
PYCODE
