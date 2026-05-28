"""Tests for the TTL cache eviction simulator."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path


TASK_ROOT = Path(os.environ.get("TASK_ROOT", Path(__file__).resolve().parent.parent))


def run_sim(payload: dict, tmp_path: Path) -> dict:
    inp = tmp_path / "in.json"
    out = tmp_path / "out.json"
    inp.write_text(json.dumps(payload))
    env = dict(os.environ)
    env["PYTHONPATH"] = str(TASK_ROOT)
    res = subprocess.run(
        [sys.executable, "-m", "ttlcache.simulate", str(inp), str(out)],
        env=env,
        cwd=str(TASK_ROOT),
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0, res.stderr
    return json.loads(out.read_text())


def test_output_shape(tmp_path):
    r = run_sim({"cache": {"hard_limit_bytes": 100, "soft_limit_bytes": 80}, "events": []}, tmp_path)
    assert set(r.keys()) == {"operations", "final_state", "stats", "errors", "valid"}
    assert set(r["final_state"].keys()) == {"entries", "total_bytes"}
    assert set(r["stats"].keys()) == {"hits", "misses", "evictions", "expirations"}


def test_put_then_get_is_hit(tmp_path):
    r = run_sim(
        {
            "cache": {"hard_limit_bytes": 100, "soft_limit_bytes": 80},
            "events": [
                {"op": "put", "key": "a", "size": 10, "ttl_ms": 5000, "at": 100},
                {"op": "get", "key": "a", "at": 200},
            ],
        },
        tmp_path,
    )
    assert r["operations"][1]["status"] == "hit"
    assert r["stats"]["hits"] == 1
    assert r["stats"]["misses"] == 0


def test_get_absent_is_miss(tmp_path):
    r = run_sim(
        {
            "cache": {"hard_limit_bytes": 100, "soft_limit_bytes": 80},
            "events": [{"op": "get", "key": "ghost", "at": 0}],
        },
        tmp_path,
    )
    assert r["operations"][0]["status"] == "miss"
    assert r["stats"]["misses"] == 1
    assert r["stats"]["hits"] == 0


def test_tick_expires_entry(tmp_path):
    r = run_sim(
        {
            "cache": {"hard_limit_bytes": 100, "soft_limit_bytes": 80},
            "events": [
                {"op": "put", "key": "k", "size": 10, "ttl_ms": 1000, "at": 0},
                {"op": "tick", "at": 1500},
            ],
        },
        tmp_path,
    )
    assert r["operations"][1]["expired"] == ["k"]
    assert r["stats"]["expirations"] == 1
    assert r["final_state"]["entries"] == []
    assert r["final_state"]["total_bytes"] == 0


def test_expiry_at_exact_moment_is_miss(tmp_path):
    # At the exact moment of expiry, get must miss (sweep first).
    r = run_sim(
        {
            "cache": {"hard_limit_bytes": 100, "soft_limit_bytes": 80},
            "events": [
                {"op": "put", "key": "k", "size": 10, "ttl_ms": 1000, "at": 0},
                {"op": "get", "key": "k", "at": 1000},
            ],
        },
        tmp_path,
    )
    assert r["operations"][1]["status"] == "miss"
    assert r["stats"]["expirations"] == 1


def test_lru_eviction_on_overflow(tmp_path):
    # Two 60-byte entries, hard=100/soft=80. Inserting the second triggers
    # eviction of the older (smaller last_access).
    r = run_sim(
        {
            "cache": {"hard_limit_bytes": 100, "soft_limit_bytes": 80},
            "events": [
                {"op": "put", "key": "old", "size": 60, "ttl_ms": 100000, "at": 0},
                {"op": "put", "key": "new", "size": 60, "ttl_ms": 100000, "at": 10},
            ],
        },
        tmp_path,
    )
    second = r["operations"][1]
    assert second["status"] == "ok"
    assert second["evicted"] == ["old"]
    assert r["stats"]["evictions"] == 1
    assert [e["key"] for e in r["final_state"]["entries"]] == ["new"]


def test_oversized_put_rejected(tmp_path):
    r = run_sim(
        {
            "cache": {"hard_limit_bytes": 100, "soft_limit_bytes": 80},
            "events": [
                {"op": "put", "key": "big", "size": 200, "ttl_ms": 1000, "at": 0},
            ],
        },
        tmp_path,
    )
    op = r["operations"][0]
    assert op["status"] == "rejected"
    assert r["final_state"]["entries"] == []
    assert any(e == "oversized" or (isinstance(e, dict) and e.get("kind") == "oversized") for e in r["errors"])
    assert r["valid"] is False


def test_get_updates_lru_order(tmp_path):
    # 3 entries of 40 bytes each => 120 > hard=100. Refill to soft=80
    # requires one eviction. Without the get on "a", "a" is LRU and evicted.
    # With the get bumping "a"'s last_access to 20, "b" becomes LRU instead.
    r = run_sim(
        {
            "cache": {"hard_limit_bytes": 100, "soft_limit_bytes": 80},
            "events": [
                {"op": "put", "key": "a", "size": 40, "ttl_ms": 100000, "at": 0},
                {"op": "put", "key": "b", "size": 40, "ttl_ms": 100000, "at": 10},
                {"op": "get", "key": "a", "at": 20},
                {"op": "put", "key": "c", "size": 40, "ttl_ms": 100000, "at": 30},
            ],
        },
        tmp_path,
    )
    last = r["operations"][3]
    assert last["evicted"] == ["b"]
    keys = sorted(e["key"] for e in r["final_state"]["entries"])
    assert keys == ["a", "c"]


def test_expirations_and_evictions_counted_separately(tmp_path):
    r = run_sim(
        {
            "cache": {"hard_limit_bytes": 100, "soft_limit_bytes": 80},
            "events": [
                {"op": "put", "key": "a", "size": 60, "ttl_ms": 5, "at": 0},
                {"op": "tick", "at": 10},
                {"op": "put", "key": "b", "size": 60, "ttl_ms": 100000, "at": 20},
                {"op": "put", "key": "c", "size": 60, "ttl_ms": 100000, "at": 30},
            ],
        },
        tmp_path,
    )
    assert r["stats"]["expirations"] == 1
    assert r["stats"]["evictions"] == 1


def test_final_entries_sorted_by_key(tmp_path):
    r = run_sim(
        {
            "cache": {"hard_limit_bytes": 1000, "soft_limit_bytes": 900},
            "events": [
                {"op": "put", "key": "zeta", "size": 10, "ttl_ms": 100000, "at": 0},
                {"op": "put", "key": "alpha", "size": 10, "ttl_ms": 100000, "at": 1},
                {"op": "put", "key": "mu", "size": 10, "ttl_ms": 100000, "at": 2},
            ],
        },
        tmp_path,
    )
    keys = [e["key"] for e in r["final_state"]["entries"]]
    assert keys == ["alpha", "mu", "zeta"]


def test_ttl_zero_means_no_expiry(tmp_path):
    r = run_sim(
        {
            "cache": {"hard_limit_bytes": 100, "soft_limit_bytes": 80},
            "events": [
                {"op": "put", "key": "permanent", "size": 10, "ttl_ms": 0, "at": 0},
                {"op": "tick", "at": 1_000_000_000},
                {"op": "get", "key": "permanent", "at": 1_000_000_001},
            ],
        },
        tmp_path,
    )
    assert r["operations"][2]["status"] == "hit"
    entry = r["final_state"]["entries"][0]
    assert entry["expires_at"] is None


def test_delete_missing_is_not_an_error(tmp_path):
    r = run_sim(
        {
            "cache": {"hard_limit_bytes": 100, "soft_limit_bytes": 80},
            "events": [{"op": "delete", "key": "ghost", "at": 0}],
        },
        tmp_path,
    )
    assert r["operations"][0]["status"] == "missing"
    assert r["errors"] == []
    assert r["valid"] is True


def test_put_overwrites_existing(tmp_path):
    r = run_sim(
        {
            "cache": {"hard_limit_bytes": 100, "soft_limit_bytes": 80},
            "events": [
                {"op": "put", "key": "k", "size": 10, "ttl_ms": 100000, "at": 0},
                {"op": "put", "key": "k", "size": 20, "ttl_ms": 100000, "at": 5},
            ],
        },
        tmp_path,
    )
    assert r["final_state"]["total_bytes"] == 20
    assert len(r["final_state"]["entries"]) == 1


def test_eviction_never_drops_just_inserted_key(tmp_path):
    # Put a 50, put b 50 (last_access 10). Tick. Now put c with last_access 20
    # of size 50: hard=100, total after insert = 150 -> must evict to soft=80.
    # Must evict a (oldest) and b (next) but never c.
    r = run_sim(
        {
            "cache": {"hard_limit_bytes": 100, "soft_limit_bytes": 80},
            "events": [
                {"op": "put", "key": "a", "size": 50, "ttl_ms": 100000, "at": 0},
                {"op": "put", "key": "b", "size": 50, "ttl_ms": 100000, "at": 10},
                {"op": "put", "key": "c", "size": 50, "ttl_ms": 100000, "at": 20},
            ],
        },
        tmp_path,
    )
    last = r["operations"][2]
    assert "c" not in last["evicted"]
    final_keys = [e["key"] for e in r["final_state"]["entries"]]
    assert "c" in final_keys
