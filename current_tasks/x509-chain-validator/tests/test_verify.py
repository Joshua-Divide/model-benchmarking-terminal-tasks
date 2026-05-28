# harbor-task x509-chain-validator
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(os.environ.get("TASK_ROOT", Path(__file__).resolve().parents[1]))


def run(tmp_path: Path, payload: dict) -> dict:
    src = tmp_path / "in.json"
    dst = tmp_path / "out.json"
    src.write_text(json.dumps(payload), encoding="utf-8")
    sys.path.insert(0, str(ROOT))
    try:
        from certchain import verify

        rc = verify.main([str(src), str(dst)])
    finally:
        try:
            sys.path.remove(str(ROOT))
        except ValueError:
            pass
    assert rc == 0, f"exit code {rc}"
    return json.loads(dst.read_text(encoding="utf-8"))


def cert(
    cid: str,
    *,
    subject: str,
    issuer: str,
    ski: str,
    aki: str | None,
    nb: str = "2020-01-01T00:00:00Z",
    na: str = "2030-01-01T00:00:00Z",
    is_ca: bool = False,
    max_path_len: int | None = None,
    key_usage: list[str] | None = None,
    eku: list[str] | None = None,
    permitted: list[str] | None = None,
    excluded: list[str] | None = None,
    san_dns: list[str] | None = None,
) -> dict:
    return {
        "id": cid,
        "subject": subject,
        "issuer": issuer,
        "ski": ski,
        "aki": aki,
        "not_before": nb,
        "not_after": na,
        "is_ca": is_ca,
        "max_path_len": max_path_len,
        "key_usage": list(key_usage or []),
        "eku": list(eku or []),
        "permitted_dns_subtrees": list(permitted or []),
        "excluded_dns_subtrees": list(excluded or []),
        "san_dns": list(san_dns or []),
    }


def verification(leaf_id: str, hostname: str, at_time: str = "2025-06-15T12:00:00Z", purpose: str = "serverAuth") -> dict:
    return {"leaf_id": leaf_id, "purpose": purpose, "hostname": hostname, "at_time": at_time}


def build_basic_chain(
    *,
    leaf_eku: list[str] | None = None,
    leaf_san: list[str] | None = None,
    leaf_nb: str = "2024-01-01T00:00:00Z",
    leaf_na: str = "2026-01-01T00:00:00Z",
    int_eku: list[str] | None = None,
    int_nb: str = "2020-01-01T00:00:00Z",
    int_na: str = "2030-01-01T00:00:00Z",
    int_max_path_len: int | None = None,
    int_is_ca: bool = True,
    int_key_usage: list[str] | None = None,
    permitted: list[str] | None = None,
    excluded: list[str] | None = None,
) -> dict:
    root = cert(
        "root",
        subject="CN=Root",
        issuer="CN=Root",
        ski="R001",
        aki=None,
        is_ca=True,
        key_usage=["keyCertSign"],
        eku=["serverAuth", "clientAuth", "codeSigning"],
    )
    intermediate = cert(
        "intermediate",
        subject="CN=Intermediate",
        issuer="CN=Root",
        ski="I001",
        aki="R001",
        nb=int_nb,
        na=int_na,
        is_ca=int_is_ca,
        max_path_len=int_max_path_len,
        key_usage=int_key_usage if int_key_usage is not None else ["keyCertSign"],
        eku=list(int_eku or []),
        permitted=list(permitted or []),
        excluded=list(excluded or []),
    )
    leaf = cert(
        "leaf",
        subject="CN=www.example.com",
        issuer="CN=Intermediate",
        ski="L001",
        aki="I001",
        nb=leaf_nb,
        na=leaf_na,
        is_ca=False,
        key_usage=["digitalSignature"],
        eku=list(leaf_eku or []),
        san_dns=list(leaf_san or ["www.example.com"]),
    )
    return {
        "trust_anchors": ["root"],
        "certificates": [root, intermediate, leaf],
        "verification": verification("leaf", "www.example.com"),
    }


def err_kinds(out: dict) -> list[str]:
    return [e["kind"] for e in out["errors"]]


def test_valid_three_cert_chain_returns_valid_true(tmp_path: Path) -> None:
    out = run(tmp_path, build_basic_chain())
    assert set(out) == {"valid", "chain", "depth", "errors"}
    assert out["valid"] is True
    assert out["chain"] == ["leaf", "intermediate", "root"]
    assert out["depth"] == 3
    assert out["errors"] == []


def test_unknown_leaf_short_circuits(tmp_path: Path) -> None:
    payload = build_basic_chain()
    payload["verification"]["leaf_id"] = "no-such-leaf"
    out = run(tmp_path, payload)
    assert out["valid"] is False
    assert err_kinds(out) == ["unknown_leaf"]
    assert out["chain"] == []


def test_expired_leaf_is_reported(tmp_path: Path) -> None:
    payload = build_basic_chain(leaf_nb="2024-01-01T00:00:00Z", leaf_na="2024-06-01T00:00:00Z")
    out = run(tmp_path, payload)
    assert "expired" in err_kinds(out)


def test_not_yet_valid_intermediate_is_reported(tmp_path: Path) -> None:
    payload = build_basic_chain(int_nb="2029-01-01T00:00:00Z", int_na="2031-01-01T00:00:00Z")
    out = run(tmp_path, payload)
    assert any(e["kind"] == "not_yet_valid" and e["cert_id"] == "intermediate" for e in out["errors"])


def test_aki_ski_mismatch_breaks_linkage(tmp_path: Path) -> None:
    payload = build_basic_chain()
    payload["certificates"][2]["aki"] = "ZZZZ"  # leaf's aki no longer matches intermediate ski
    out = run(tmp_path, payload)
    # With ZZZZ != I001 the chain builder cannot find a candidate either, so we
    # expect either aki_ski_mismatch or incomplete_chain; the rule is that a
    # non-null AKI must match the parent SKI.  In our chain-builder it triggers
    # incomplete_chain because we require subject+aki match upfront.
    assert "incomplete_chain" in err_kinds(out)


def test_non_ca_intermediate_emits_not_ca(tmp_path: Path) -> None:
    payload = build_basic_chain(int_is_ca=False)
    out = run(tmp_path, payload)
    assert "not_ca" in err_kinds(out)


def test_missing_key_cert_sign_on_intermediate(tmp_path: Path) -> None:
    payload = build_basic_chain(int_key_usage=["digitalSignature"])
    out = run(tmp_path, payload)
    assert "missing_key_cert_sign" in err_kinds(out)


def test_max_path_len_zero_blocks_two_intermediates(tmp_path: Path) -> None:
    # root -> intA(max_path_len=0) -> intB -> leaf
    payload = {
        "trust_anchors": ["root"],
        "certificates": [
            cert("root", subject="CN=Root", issuer="CN=Root", ski="R", aki=None, is_ca=True, key_usage=["keyCertSign"]),
            cert(
                "intA",
                subject="CN=A",
                issuer="CN=Root",
                ski="A",
                aki="R",
                is_ca=True,
                max_path_len=0,
                key_usage=["keyCertSign"],
            ),
            cert("intB", subject="CN=B", issuer="CN=A", ski="B", aki="A", is_ca=True, key_usage=["keyCertSign"]),
            cert(
                "leaf",
                subject="CN=www.example.com",
                issuer="CN=B",
                ski="L",
                aki="B",
                is_ca=False,
                key_usage=["digitalSignature"],
                san_dns=["www.example.com"],
            ),
        ],
        "verification": verification("leaf", "www.example.com"),
    }
    out = run(tmp_path, payload)
    assert "max_path_len_exceeded" in err_kinds(out)


def test_eku_intersection_empty(tmp_path: Path) -> None:
    payload = build_basic_chain(leaf_eku=["clientAuth"], int_eku=["serverAuth"])
    # leaf only has clientAuth, intermediate only has serverAuth; intersection = {} for serverAuth purpose
    out = run(tmp_path, payload)
    assert "eku_intersection_empty" in err_kinds(out)


def test_name_constraint_excluded_blocks_san(tmp_path: Path) -> None:
    payload = build_basic_chain(excluded=["example.com"], leaf_san=["www.example.com"])
    out = run(tmp_path, payload)
    assert "name_constraint_excluded" in err_kinds(out)


def test_name_constraint_not_permitted(tmp_path: Path) -> None:
    payload = build_basic_chain(permitted=["other.example"], leaf_san=["www.example.com"])
    out = run(tmp_path, payload)
    assert "name_constraint_not_permitted" in err_kinds(out)


def test_hostname_not_in_san_set(tmp_path: Path) -> None:
    payload = build_basic_chain(leaf_san=["other.example.com"])
    out = run(tmp_path, payload)
    assert "hostname_not_covered" in err_kinds(out)


def test_wildcard_san_covers_single_label(tmp_path: Path) -> None:
    payload = build_basic_chain(leaf_san=["*.example.com"])
    payload["verification"]["hostname"] = "www.example.com"
    out = run(tmp_path, payload)
    assert out["valid"] is True
    payload2 = build_basic_chain(leaf_san=["*.example.com"])
    payload2["verification"]["hostname"] = "a.b.example.com"
    out2 = run(tmp_path, payload2)
    assert "hostname_not_covered" in err_kinds(out2)
