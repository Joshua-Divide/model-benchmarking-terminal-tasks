# harbor-task x509-chain-validator
#!/usr/bin/env bash
set -euo pipefail

script_dir="$(cd "$(dirname "$0")" && pwd)"
task_root=""
for candidate in "$PWD" "$script_dir/.." "/workspace" "/app" "/task"; do
  if [ -f "$candidate/certchain/verify.py" ]; then
    task_root="$(cd "$candidate" && pwd)"
    break
  fi
done
if [ -z "$task_root" ]; then
  echo "could not locate task root containing certchain/verify.py" >&2
  exit 1
fi

cd "$task_root"
cat > certchain/verify.py <<'PYCODE'
from __future__ import annotations

import datetime as _dt
import json
import sys
from typing import Any


def parse_time(value: str) -> _dt.datetime:
    if not isinstance(value, str) or not value.endswith("Z"):
        raise ValueError(f"bad RFC3339 utc timestamp: {value!r}")
    return _dt.datetime.fromisoformat(value.replace("Z", "+00:00"))


def is_self_signed(cert: dict[str, Any]) -> bool:
    if cert["subject"] != cert["issuer"]:
        return False
    aki = cert.get("aki")
    return aki is None or aki == cert["ski"]


def build_chain(certs_by_id: dict[str, dict[str, Any]], leaf_id: str, trust_anchors: set[str]):
    chain: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    cur = certs_by_id.get(leaf_id)
    if cur is None:
        return chain, [{"cert_id": leaf_id, "kind": "unknown_leaf", "detail": "no such certificate"}]
    while True:
        chain.append(cur)
        if is_self_signed(cur):
            if cur["id"] not in trust_anchors:
                errors.append(
                    {"cert_id": cur["id"], "kind": "untrusted_root", "detail": "self-signed but not in trust anchors"}
                )
            return chain, errors
        candidates = [
            c
            for c in certs_by_id.values()
            if c["subject"] == cur["issuer"] and (cur.get("aki") is None or cur.get("aki") == c["ski"])
        ]
        if not candidates:
            errors.append(
                {"cert_id": cur["id"], "kind": "incomplete_chain", "detail": "no parent certificate found"}
            )
            return chain, errors
        candidates.sort(key=lambda c: c["id"])
        cur = candidates[0]
        if any(c is cur for c in chain):
            errors.append(
                {"cert_id": cur["id"], "kind": "incomplete_chain", "detail": "cycle in chain"}
            )
            return chain, errors


def dns_subtree_match(name: str, subtree: str) -> bool:
    name = name.lower().rstrip(".")
    subtree = subtree.lower().rstrip(".")
    if name == subtree:
        return True
    return name.endswith("." + subtree)


def san_covers_hostname(san: str, hostname: str) -> bool:
    san = san.lower().rstrip(".")
    host = hostname.lower().rstrip(".")
    if san.startswith("*."):
        rest = san[2:]
        if "." not in host:
            return False
        head, tail = host.split(".", 1)
        return bool(head) and "*" not in head and tail == rest
    return san == host


def validate(payload: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise ValueError("payload must be object")
    certs_in = payload["certificates"]
    if not isinstance(certs_in, list):
        raise ValueError("certificates must be list")
    by_id: dict[str, dict[str, Any]] = {}
    for c in certs_in:
        cid = c["id"]
        if cid in by_id:
            raise ValueError(f"duplicate cert id: {cid}")
        nb = parse_time(c["not_before"])
        na = parse_time(c["not_after"])
        if nb > na:
            raise ValueError(f"cert {cid}: not_before > not_after")
        by_id[cid] = {
            "id": cid,
            "subject": c["subject"],
            "issuer": c["issuer"],
            "ski": c["ski"],
            "aki": c.get("aki"),
            "not_before": nb,
            "not_after": na,
            "is_ca": bool(c["is_ca"]),
            "max_path_len": c.get("max_path_len"),
            "key_usage": list(c.get("key_usage", [])),
            "eku": list(c.get("eku", [])),
            "permitted": list(c.get("permitted_dns_subtrees", [])),
            "excluded": list(c.get("excluded_dns_subtrees", [])),
            "san_dns": list(c.get("san_dns", [])),
        }
    ver = payload["verification"]
    leaf_id = ver["leaf_id"]
    purpose = ver["purpose"]
    hostname = ver["hostname"]
    at_time = parse_time(ver["at_time"])
    trust = set(payload["trust_anchors"])

    chain, build_errors = build_chain(by_id, leaf_id, trust)
    if build_errors and any(e["kind"] in ("unknown_leaf",) for e in build_errors):
        return {
            "valid": False,
            "chain": [c["id"] for c in chain],
            "depth": len(chain),
            "errors": build_errors,
        }
    errors: list[dict[str, Any]] = list(build_errors)

    # Sweep leaf -> root
    for idx, cert in enumerate(chain):
        is_leaf = idx == 0
        is_root = idx == len(chain) - 1
        is_intermediate = not is_leaf and not is_root
        if at_time > cert["not_after"]:
            errors.append({"cert_id": cert["id"], "kind": "expired", "detail": f"not_after={cert['not_after'].isoformat()}"})
        if at_time < cert["not_before"]:
            errors.append({"cert_id": cert["id"], "kind": "not_yet_valid", "detail": f"not_before={cert['not_before'].isoformat()}"})
        if idx + 1 < len(chain):
            parent = chain[idx + 1]
            if cert["issuer"] != parent["subject"]:
                errors.append({"cert_id": cert["id"], "kind": "issuer_subject_mismatch", "detail": cert["issuer"]})
            if cert.get("aki") is not None and cert.get("aki") != parent["ski"]:
                errors.append({"cert_id": cert["id"], "kind": "aki_ski_mismatch", "detail": cert["aki"]})
        if is_intermediate and not cert["is_ca"]:
            errors.append({"cert_id": cert["id"], "kind": "not_ca", "detail": "basicConstraints CA=false"})
        # signs a child below?  cert is not the leaf and is in chain
        if not is_leaf:
            ku = cert["key_usage"]
            if ku and "keyCertSign" not in ku:
                errors.append({"cert_id": cert["id"], "kind": "missing_key_cert_sign", "detail": str(ku)})

    # Root-to-leaf sweep for max_path_len
    chain_root_first = list(reversed(chain))
    for idx, cert in enumerate(chain_root_first):
        if cert["max_path_len"] is None:
            continue
        # number of intermediate CAs below this cert (exclusive of leaf and this cert)
        below = chain_root_first[idx + 1 :]
        intermediates_below = sum(
            1 for c in below[:-1] if c["is_ca"]
        ) if len(below) >= 1 else 0
        if intermediates_below > cert["max_path_len"]:
            errors.append(
                {
                    "cert_id": cert["id"],
                    "kind": "max_path_len_exceeded",
                    "detail": f"max={cert['max_path_len']}, below={intermediates_below}",
                }
            )

    # EKU intersection
    non_empty_ekus = [set(c["eku"]) for c in chain if c["eku"]]
    if non_empty_ekus:
        intersection = set.intersection(*non_empty_ekus)
        if purpose not in intersection:
            errors.append({"cert_id": chain[0]["id"], "kind": "eku_intersection_empty", "detail": purpose})

    # Cumulative name constraints
    permitted: list[str] = []
    permitted_set_present = False
    excluded: list[str] = []
    for cert in chain[1:]:  # CAs above the leaf
        if cert["permitted"]:
            permitted_set_present = True
            permitted.extend(cert["permitted"])
        excluded.extend(cert["excluded"])
    for san in chain[0]["san_dns"]:
        san_clean = san[2:] if san.startswith("*.") else san
        if any(dns_subtree_match(san_clean, s) for s in excluded):
            errors.append({"cert_id": chain[0]["id"], "kind": "name_constraint_excluded", "detail": san})
    if permitted_set_present:
        for san in chain[0]["san_dns"]:
            san_clean = san[2:] if san.startswith("*.") else san
            if not any(dns_subtree_match(san_clean, s) for s in permitted):
                errors.append({"cert_id": chain[0]["id"], "kind": "name_constraint_not_permitted", "detail": san})

    # Hostname coverage
    if not any(san_covers_hostname(s, hostname) for s in chain[0]["san_dns"]):
        errors.append({"cert_id": chain[0]["id"], "kind": "hostname_not_covered", "detail": hostname})

    return {
        "valid": not errors,
        "chain": [c["id"] for c in chain],
        "depth": len(chain),
        "errors": errors,
    }


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 2:
        print("usage: python -m certchain.verify INPUT.json OUTPUT.json", file=sys.stderr)
        return 2
    try:
        with open(args[0], encoding="utf-8") as handle:
            payload = json.load(handle)
        out = validate(payload)
    except (ValueError, KeyError, TypeError) as exc:
        print(f"verify error: {exc}", file=sys.stderr)
        return 2
    with open(args[1], "w", encoding="utf-8") as handle:
        json.dump(out, handle, indent=2, sort_keys=True)
        handle.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
PYCODE
