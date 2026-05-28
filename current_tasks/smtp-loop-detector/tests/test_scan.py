# harbor-task smtp-loop-detector
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(os.environ.get("TASK_ROOT", Path(__file__).resolve().parents[1]))


def run_scan(tmp_path: Path, payload: dict) -> dict:
    src = tmp_path / "m.json"
    dst = tmp_path / "m_out.json"
    src.write_text(json.dumps(payload), encoding="utf-8")
    sys.path.insert(0, str(ROOT))
    try:
        from smtploop import scan
        rc = scan.main([str(src), str(dst)])
    finally:
        try:
            sys.path.remove(str(ROOT))
        except ValueError:
            pass
    assert rc == 0
    return json.loads(dst.read_text(encoding="utf-8"))


def hop(by, from_host, ts=0):
    return {"by": by, "from_host": from_host, "timestamp": ts}


def msg(id_, from_addr, to_addr, chain=None):
    return {"id": id_, "from": from_addr, "to": to_addr, "received_chain": list(chain or [])}


def envelope(messages, mx=None, aliases=None, hop_max=25):
    return {
        "messages": list(messages),
        "mx_table": dict(mx or {"b.com": [{"host": "mx.b.com", "pref": 10}]}),
        "aliases": dict(aliases or {}),
        "hop_max": hop_max,
    }


def test_output_shape(tmp_path: Path) -> None:
    out = run_scan(tmp_path, envelope([]))
    assert set(out) == {"verdicts", "errors", "valid"}


def test_clean_message_is_ok(tmp_path: Path) -> None:
    chain = [hop("mx.b.com", "out.a.com")]
    out = run_scan(tmp_path, envelope([msg("m1", "a@a.com", "b@b.com", chain)]))
    [v] = out["verdicts"]
    assert v["status"] == "ok"
    assert v["final_recipients"] == ["b@b.com"]


def test_host_loop_detected(tmp_path: Path) -> None:
    chain = [
        hop("mx.b.com", "out.a.com"),
        hop("relay.b.com", "mx.b.com"),
        hop("mx.b.com", "relay.b.com"),
    ]
    out = run_scan(tmp_path, envelope([msg("m1", "a@a.com", "b@b.com", chain)]))
    [v] = out["verdicts"]
    assert v["status"] == "host_loop"


def test_hop_limit_exceeded(tmp_path: Path) -> None:
    chain = [hop(f"h{i}", f"h{i-1}" if i > 0 else "src", i) for i in range(6)]
    out = run_scan(tmp_path, envelope([msg("m1", "a@a.com", "b@b.com", chain)], hop_max=5))
    [v] = out["verdicts"]
    assert v["status"] == "hop_limit_exceeded"


def test_self_relay_detected(tmp_path: Path) -> None:
    chain = [hop("mx.b.com", "mx.b.com")]
    out = run_scan(tmp_path, envelope([msg("m1", "a@a.com", "b@b.com", chain)]))
    [v] = out["verdicts"]
    assert v["status"] == "self_relay"


def test_chain_break_detected(tmp_path: Path) -> None:
    chain = [
        hop("mx1.b.com", "out.a.com"),
        hop("mx2.b.com", "completely-unrelated.com"),
    ]
    out = run_scan(tmp_path, envelope([msg("m1", "a@a.com", "b@b.com", chain)]))
    [v] = out["verdicts"]
    assert v["status"] == "chain_break"


def test_unknown_mx_for_recipient_domain(tmp_path: Path) -> None:
    chain = [hop("mx.x.com", "out.a.com")]
    out = run_scan(tmp_path, envelope([msg("m1", "a@a.com", "b@unknown.com", chain)]))
    [v] = out["verdicts"]
    assert v["status"] == "unknown_mx"


def test_alias_cycle_detected(tmp_path: Path) -> None:
    aliases = {"a@a.com": ["b@a.com"], "b@a.com": ["a@a.com"]}
    chain = [hop("mx.a.com", "src")]
    out = run_scan(tmp_path, envelope(
        [msg("m1", "x@x.com", "a@a.com", chain)],
        mx={"a.com": [{"host": "mx.a.com", "pref": 10}]},
        aliases=aliases,
    ))
    [v] = out["verdicts"]
    assert v["status"] == "alias_cycle"


def test_alias_expansion_to_two_levels(tmp_path: Path) -> None:
    aliases = {"top@b.com": ["middle@b.com"], "middle@b.com": ["leaf1@b.com", "leaf2@b.com"]}
    chain = [hop("mx.b.com", "src")]
    out = run_scan(tmp_path, envelope(
        [msg("m1", "x@x.com", "top@b.com", chain)],
        aliases=aliases,
    ))
    [v] = out["verdicts"]
    assert v["status"] == "ok"
    assert v["final_recipients"] == ["leaf1@b.com", "leaf2@b.com"]


def test_duplicate_message_id_flagged(tmp_path: Path) -> None:
    chain = [hop("mx.b.com", "src")]
    out = run_scan(tmp_path, envelope([
        msg("m1", "a@a.com", "b@b.com", chain),
        msg("m1", "a@a.com", "b@b.com", chain),
    ]))
    assert any(e["kind"] == "duplicate_message_id" for e in out["errors"])
    assert out["valid"] is False


def test_verdicts_sorted_by_id(tmp_path: Path) -> None:
    chain = [hop("mx.b.com", "src")]
    out = run_scan(tmp_path, envelope([
        msg("zeta", "a@a.com", "b@b.com", chain),
        msg("alpha", "a@a.com", "b@b.com", chain),
    ]))
    ids = [v["id"] for v in out["verdicts"]]
    assert ids == ["alpha", "zeta"]
