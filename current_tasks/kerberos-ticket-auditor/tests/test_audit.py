# harbor-task kerberos-ticket-auditor
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(os.environ.get("TASK_ROOT", Path(__file__).resolve().parents[1]))


def call(tmp_path: Path, payload: dict) -> dict:
    src = tmp_path / "k.json"
    dst = tmp_path / "k_out.json"
    src.write_text(json.dumps(payload), encoding="utf-8")
    sys.path.insert(0, str(ROOT))
    try:
        from krbcheck import audit
        rc = audit.main([str(src), str(dst)])
    finally:
        try:
            sys.path.remove(str(ROOT))
        except ValueError:
            pass
    assert rc == 0
    return json.loads(dst.read_text(encoding="utf-8"))


def kdc(clock=1000, skew=300, lifetime=36000, enctypes=("aes256-cts", "rc4-hmac")):
    return {
        "clock_now": clock,
        "max_skew_sec": skew,
        "ticket_lifetime_max": lifetime,
        "supported_enctypes": list(enctypes),
    }


def ticket(
    id_, kind, client, server, issued_at=1000, start=1000, end=2000, renew=3000,
    enctype="aes256-cts", flags=("forwardable",), pac=("S-A",),
    evidence=None, delegated_for=None,
):
    return {
        "id": id_,
        "kind": kind,
        "client": client,
        "server": server,
        "issued_at": issued_at,
        "starttime": start,
        "endtime": end,
        "renew_till": renew,
        "enctype": enctype,
        "flags": list(flags),
        "pac_sids": list(pac),
        "evidence_ticket": evidence,
        "delegated_for": delegated_for,
    }


def pkt(tickets, principals=None, k=None):
    if principals is None:
        principals = ["alice@CORP", "svc/web@CORP", "krbtgt/CORP@CORP", "svc/db@CORP"]
    return {"principals": list(principals), "kdc": k or kdc(), "tickets": list(tickets)}


def test_output_schema(tmp_path: Path) -> None:
    out = call(tmp_path, pkt([ticket("t1", "TGT", "alice@CORP", "krbtgt/CORP@CORP")]))
    assert set(out) == {"valid_tickets", "errors", "valid"}


def test_valid_tgt_is_accepted(tmp_path: Path) -> None:
    out = call(tmp_path, pkt([ticket("t1", "TGT", "alice@CORP", "krbtgt/CORP@CORP")]))
    assert out["valid_tickets"] == ["t1"]
    assert out["errors"] == []
    assert out["valid"] is True


def test_clock_skew_outside_window_is_rejected(tmp_path: Path) -> None:
    out = call(tmp_path, pkt([ticket("t1", "TGT", "alice@CORP", "krbtgt/CORP@CORP", issued_at=100)]))
    [err] = out["errors"]
    assert err["kind"] == "clock_skew"


def test_lifetime_exceeding_max_is_rejected(tmp_path: Path) -> None:
    k = kdc(lifetime=500)
    out = call(tmp_path, pkt([ticket("t1", "TGT", "alice@CORP", "krbtgt/CORP@CORP", start=1000, end=2000)], k=k))
    [err] = out["errors"]
    assert err["kind"] == "lifetime_exceeded"


def test_renew_till_before_endtime_is_rejected(tmp_path: Path) -> None:
    out = call(tmp_path, pkt([ticket("t1", "TGT", "alice@CORP", "krbtgt/CORP@CORP", end=5000, renew=4000)]))
    [err] = out["errors"]
    assert err["kind"] == "renew_window_invalid"


def test_unsupported_enctype_is_rejected(tmp_path: Path) -> None:
    out = call(tmp_path, pkt([ticket("t1", "TGT", "alice@CORP", "krbtgt/CORP@CORP", enctype="des-cbc")]))
    [err] = out["errors"]
    assert err["kind"] == "unsupported_enctype"


def test_tgt_server_mismatched_realm_is_rejected(tmp_path: Path) -> None:
    principals = ["alice@CORP", "krbtgt/CORP@CORP", "krbtgt/OTHER@OTHER"]
    out = call(tmp_path, pkt([ticket("t1", "TGT", "alice@CORP", "krbtgt/OTHER@OTHER")], principals=principals))
    [err] = out["errors"]
    assert err["kind"] == "tgt_server_wrong"


def test_s4u2self_without_forwardable_is_rejected(tmp_path: Path) -> None:
    t = ticket("t1", "S4U2Self", "svc/web@CORP", "svc/web@CORP", flags=["renewable"], delegated_for="svc/web@CORP")
    out = call(tmp_path, pkt([t]))
    [err] = out["errors"]
    assert err["kind"] == "s4u2self_not_forwardable"


def test_s4u2self_delegate_mismatch_is_rejected(tmp_path: Path) -> None:
    t = ticket("t1", "S4U2Self", "svc/web@CORP", "svc/web@CORP", flags=["forwardable"], delegated_for="alice@CORP")
    out = call(tmp_path, pkt([t]))
    [err] = out["errors"]
    assert err["kind"] == "s4u2self_delegate_mismatch"


def test_s4u2proxy_missing_evidence_is_rejected(tmp_path: Path) -> None:
    t = ticket("p1", "S4U2Proxy", "alice@CORP", "svc/db@CORP", flags=["forwardable"], evidence=None)
    out = call(tmp_path, pkt([t]))
    [err] = out["errors"]
    assert err["kind"] == "s4u2proxy_no_evidence"


def test_s4u2proxy_evidence_wrong_kind_is_rejected(tmp_path: Path) -> None:
    e = ticket("e1", "TGT", "alice@CORP", "krbtgt/CORP@CORP")
    p = ticket("p1", "S4U2Proxy", "alice@CORP", "svc/db@CORP", flags=["forwardable"], evidence="e1")
    out = call(tmp_path, pkt([e, p]))
    kinds = {er["ticket"]: er["kind"] for er in out["errors"]}
    assert kinds.get("p1") == "s4u2proxy_evidence_wrong_kind"


def test_s4u2proxy_evidence_client_mismatch_is_rejected(tmp_path: Path) -> None:
    e = ticket("e1", "S4U2Self", "svc/web@CORP", "svc/web@CORP", flags=["forwardable"], delegated_for="svc/web@CORP")
    p = ticket("p1", "S4U2Proxy", "alice@CORP", "svc/db@CORP", flags=["forwardable"], evidence="e1")
    out = call(tmp_path, pkt([e, p]))
    kinds = {er["ticket"]: er["kind"] for er in out["errors"]}
    assert kinds.get("p1") == "s4u2proxy_evidence_client_mismatch"


def test_pac_sid_mismatch_between_tickets_for_same_client(tmp_path: Path) -> None:
    a = ticket("a1", "TGT", "alice@CORP", "krbtgt/CORP@CORP", pac=("S-A",))
    b = ticket("a2", "TGS", "alice@CORP", "svc/web@CORP", pac=("S-B",))
    out = call(tmp_path, pkt([a, b]))
    kinds = {er["ticket"]: er["kind"] for er in out["errors"]}
    assert kinds.get("a2") == "pac_sid_mismatch"


def test_unknown_principal_is_rejected(tmp_path: Path) -> None:
    out = call(tmp_path, pkt([ticket("t1", "TGT", "ghost@CORP", "krbtgt/CORP@CORP")], principals=["krbtgt/CORP@CORP"]))
    [err] = out["errors"]
    assert err["kind"] == "unknown_principal"
