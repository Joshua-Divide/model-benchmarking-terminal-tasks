# harbor-task redis-stream-pel-reconciler
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(os.environ.get("TASK_ROOT", Path(__file__).resolve().parents[1]))


def replay(tmp_path: Path, payload: dict) -> dict:
    src = tmp_path / "r.json"
    dst = tmp_path / "r_out.json"
    src.write_text(json.dumps(payload), encoding="utf-8")
    sys.path.insert(0, str(ROOT))
    try:
        from redispel import replay as mod
        rc = mod.main([str(src), str(dst)])
    finally:
        try:
            sys.path.remove(str(ROOT))
        except ValueError:
            pass
    assert rc == 0
    return json.loads(dst.read_text(encoding="utf-8"))


def xadd(id_, fields=None):
    return {"op": "XADD", "id": id_, "fields": dict(fields or {})}


def xreadgroup(group, consumer, ids, at=0):
    return {"op": "XREADGROUP", "group": group, "consumer": consumer, "ids": list(ids), "at": at}


def xack(group, ids):
    return {"op": "XACK", "group": group, "ids": list(ids)}


def xclaim(group, consumer, ids, min_idle_ms=0, at=0):
    return {"op": "XCLAIM", "group": group, "consumer": consumer, "ids": list(ids), "min_idle_ms": min_idle_ms, "at": at}


def xautoclaim(group, consumer, min_idle_ms=0, at=0, count=10):
    return {"op": "XAUTOCLAIM", "group": group, "consumer": consumer, "min_idle_ms": min_idle_ms, "at": at, "count": count}


def script(events, groups=None):
    return {"groups": list(groups or ["g1"]), "events": list(events)}


def test_output_shape(tmp_path: Path) -> None:
    out = replay(tmp_path, script([]))
    assert set(out) == {"stream_ids", "pending_per_group", "errors", "valid"}


def test_xadd_then_readgroup_puts_entry_in_pel(tmp_path: Path) -> None:
    out = replay(tmp_path, script([
        xadd("1-0"), xreadgroup("g1", "c1", ["1-0"], at=100),
    ]))
    pel = out["pending_per_group"]["g1"]
    assert len(pel) == 1
    assert pel[0]["consumer"] == "c1"
    assert pel[0]["delivery_count"] == 1


def test_xack_removes_from_pel(tmp_path: Path) -> None:
    out = replay(tmp_path, script([
        xadd("1-0"),
        xreadgroup("g1", "c1", ["1-0"], at=100),
        xack("g1", ["1-0"]),
    ]))
    assert out["pending_per_group"].get("g1", []) == []


def test_xclaim_transfers_ownership_when_idle_enough(tmp_path: Path) -> None:
    out = replay(tmp_path, script([
        xadd("1-0"),
        xreadgroup("g1", "c1", ["1-0"], at=100),
        xclaim("g1", "c2", ["1-0"], min_idle_ms=1000, at=2000),
    ]))
    [entry] = out["pending_per_group"]["g1"]
    assert entry["consumer"] == "c2"
    assert entry["delivery_count"] == 2


def test_xclaim_refuses_when_idle_below_threshold(tmp_path: Path) -> None:
    out = replay(tmp_path, script([
        xadd("1-0"),
        xreadgroup("g1", "c1", ["1-0"], at=100),
        xclaim("g1", "c2", ["1-0"], min_idle_ms=5000, at=200),
    ]))
    assert any(e["kind"] == "claim_min_idle_unmet" for e in out["errors"])
    [entry] = out["pending_per_group"]["g1"]
    assert entry["consumer"] == "c1"


def test_xautoclaim_batch_claims_stale_entries_up_to_count(tmp_path: Path) -> None:
    events = [xadd(f"{i}-0") for i in range(1, 6)]
    events += [xreadgroup("g1", "c1", [f"{i}-0"], at=100) for i in range(1, 6)]
    events.append(xautoclaim("g1", "c2", min_idle_ms=1000, at=2000, count=3))
    out = replay(tmp_path, script(events))
    by_consumer: dict[str, int] = {}
    for entry in out["pending_per_group"]["g1"]:
        by_consumer[entry["consumer"]] = by_consumer.get(entry["consumer"], 0) + 1
    assert by_consumer.get("c2", 0) == 3
    assert by_consumer.get("c1", 0) == 2


def test_redelivery_to_same_consumer_increments_delivery_count(tmp_path: Path) -> None:
    out = replay(tmp_path, script([
        xadd("1-0"),
        xreadgroup("g1", "c1", ["1-0"], at=100),
        xreadgroup("g1", "c1", ["1-0"], at=200),
    ]))
    [entry] = out["pending_per_group"]["g1"]
    assert entry["delivery_count"] == 2
    assert entry["last_delivered_ms"] == 200


def test_ack_not_pending_emits_error(tmp_path: Path) -> None:
    out = replay(tmp_path, script([xadd("1-0"), xack("g1", ["1-0"])]))
    assert any(e["kind"] == "ack_not_pending" for e in out["errors"])


def test_unknown_group_is_an_error(tmp_path: Path) -> None:
    out = replay(tmp_path, script([
        xadd("1-0"),
        xreadgroup("ghost", "c1", ["1-0"], at=100),
    ]))
    assert any(e["kind"] == "unknown_group" for e in out["errors"])


def test_id_sorting_uses_millis_then_seq(tmp_path: Path) -> None:
    out = replay(tmp_path, script([
        xadd("100-0"), xadd("10-5"), xadd("10-1"),
    ]))
    assert out["stream_ids"] == ["10-1", "10-5", "100-0"]


def test_multiple_groups_independent_pel(tmp_path: Path) -> None:
    out = replay(tmp_path, script([
        xadd("1-0"),
        xreadgroup("g1", "c1", ["1-0"], at=100),
        xreadgroup("g2", "c1", ["1-0"], at=100),
    ], groups=["g1", "g2"]))
    assert len(out["pending_per_group"]["g1"]) == 1
    assert len(out["pending_per_group"]["g2"]) == 1
