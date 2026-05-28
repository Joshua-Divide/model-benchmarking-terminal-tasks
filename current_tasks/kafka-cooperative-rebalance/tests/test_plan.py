# harbor-task kafka-cooperative-rebalance
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(os.environ.get("TASK_ROOT", Path(__file__).resolve().parents[1]))


def drive(tmp_path: Path, payload: dict) -> dict:
    inp = tmp_path / "rb.json"
    out = tmp_path / "rb_out.json"
    inp.write_text(json.dumps(payload), encoding="utf-8")
    sys.path.insert(0, str(ROOT))
    try:
        from kafkarebal import plan
        code = plan.main([str(inp), str(out)])
    finally:
        try:
            sys.path.remove(str(ROOT))
        except ValueError:
            pass
    assert code == 0, f"exit {code}"
    return json.loads(out.read_text(encoding="utf-8"))


def tp(topic, partition):
    return {"topic": topic, "partition": partition}


def cnsmr(cid, subs, owned=None):
    return {"id": cid, "subscribed": list(subs), "owned": list(owned or [])}


def payload(topics, consumers, generation=1, protocol="cooperative-sticky"):
    return {
        "topics": [{"name": n, "partitions": p} for n, p in topics],
        "consumers": list(consumers),
        "generation": generation,
        "protocol": protocol,
    }


def test_schema_keys_are_exact(tmp_path: Path) -> None:
    out = drive(tmp_path, payload([("orders", 1)], [cnsmr("c1", ["orders"])]))
    assert set(out) == {"generation", "protocol", "assignments", "pending_assignment", "unassigned", "errors", "valid"}


def test_generation_increments(tmp_path: Path) -> None:
    out = drive(tmp_path, payload([("orders", 1)], [cnsmr("c1", ["orders"])], generation=42))
    assert out["generation"] == 43


def test_single_consumer_owns_all_partitions(tmp_path: Path) -> None:
    owned = [tp("orders", 0), tp("orders", 1), tp("orders", 2)]
    out = drive(tmp_path, payload([("orders", 3)], [cnsmr("c1", ["orders"], owned)]))
    [a] = out["assignments"]
    assert a["next_owned"] == [tp("orders", 0), tp("orders", 1), tp("orders", 2)]
    assert a["revoked"] == []
    assert out["pending_assignment"] == []


def test_cooperative_new_consumer_gets_pending_not_immediate(tmp_path: Path) -> None:
    consumers = [
        cnsmr("c1", ["orders"], [tp("orders", 0), tp("orders", 1), tp("orders", 2), tp("orders", 3)]),
        cnsmr("c2", ["orders"], []),
    ]
    out = drive(tmp_path, payload([("orders", 4)], consumers))
    by_id = {a["consumer"]: a for a in out["assignments"]}
    assert by_id["c1"]["revoked"] == [tp("orders", 2), tp("orders", 3)]
    assert by_id["c1"]["next_owned"] == [tp("orders", 0), tp("orders", 1)]
    assert by_id["c2"]["next_owned"] == []
    pending_for_c2 = [p for p in out["pending_assignment"] if p["target_consumer"] == "c2"]
    assert len(pending_for_c2) == 2


def test_eager_revokes_all_and_assigns_in_one_step(tmp_path: Path) -> None:
    consumers = [
        cnsmr("c1", ["orders"], [tp("orders", 0), tp("orders", 1), tp("orders", 2), tp("orders", 3)]),
        cnsmr("c2", ["orders"], []),
    ]
    out = drive(tmp_path, payload([("orders", 4)], consumers, protocol="eager"))
    by_id = {a["consumer"]: a for a in out["assignments"]}
    assert by_id["c1"]["revoked"] == [tp("orders", 0), tp("orders", 1), tp("orders", 2), tp("orders", 3)]
    assert len(by_id["c1"]["next_owned"]) == 2
    assert len(by_id["c2"]["next_owned"]) == 2
    assert out["pending_assignment"] == []


def test_topic_with_no_subscriber_goes_unassigned(tmp_path: Path) -> None:
    out = drive(tmp_path, payload([("orphan", 3)], [cnsmr("c1", ["other"])]))
    assert out["unassigned"] == [tp("orphan", 0), tp("orphan", 1), tp("orphan", 2)]


def test_leftover_partitions_distribute_by_id_ascending(tmp_path: Path) -> None:
    consumers = [cnsmr("c3", ["t"]), cnsmr("c1", ["t"]), cnsmr("c2", ["t"])]
    out = drive(tmp_path, payload([("t", 7)], consumers))
    pending = out["pending_assignment"]
    counts: dict[str, int] = {"c1": 0, "c2": 0, "c3": 0}
    for entry in pending:
        counts[entry["target_consumer"]] += 1
    assert counts["c1"] == 3
    assert counts["c2"] == 2
    assert counts["c3"] == 2


def test_partition_owned_twice_is_an_error(tmp_path: Path) -> None:
    consumers = [
        cnsmr("c1", ["orders"], [tp("orders", 0)]),
        cnsmr("c2", ["orders"], [tp("orders", 0)]),
    ]
    out = drive(tmp_path, payload([("orders", 1)], consumers))
    assert any(e["kind"] == "partition_owned_twice" for e in out["errors"])
    assert out["valid"] is False


def test_unknown_protocol_is_an_error(tmp_path: Path) -> None:
    out = drive(tmp_path, payload([("orders", 1)], [cnsmr("c1", ["orders"])], protocol="weird"))
    assert any(e["kind"] == "unknown_protocol" for e in out["errors"])


def test_assignments_ordered_by_consumer_id_ascending(tmp_path: Path) -> None:
    consumers = [cnsmr("zeta", ["t"]), cnsmr("alpha", ["t"]), cnsmr("mu", ["t"])]
    out = drive(tmp_path, payload([("t", 3)], consumers))
    ids = [a["consumer"] for a in out["assignments"]]
    assert ids == ["alpha", "mu", "zeta"]


def test_next_owned_within_consumer_ordered_by_topic_then_partition(tmp_path: Path) -> None:
    owned = [tp("orders", 5), tp("orders", 0), tp("events", 2), tp("events", 0)]
    out = drive(tmp_path, payload([("orders", 6), ("events", 4)], [cnsmr("c1", ["orders", "events"], owned)]))
    [a] = out["assignments"]
    seq = [(x["topic"], x["partition"]) for x in a["next_owned"]]
    assert seq == sorted(seq)


def test_unknown_topic_in_subscription_drops_quietly_and_records_error(tmp_path: Path) -> None:
    consumers = [cnsmr("c1", ["orders", "ghost"])]
    out = drive(tmp_path, payload([("orders", 2)], consumers))
    assert any(e["kind"] == "unknown_topic" for e in out["errors"])
    [a] = out["assignments"]
    # c1 still gets orders partitions
    assert len(a["next_owned"]) + len([p for p in out["pending_assignment"] if p["target_consumer"] == "c1"]) == 2
