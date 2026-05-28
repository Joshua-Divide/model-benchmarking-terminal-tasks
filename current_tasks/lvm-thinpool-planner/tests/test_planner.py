# harbor-task lvm-thinpool-planner
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(os.environ.get("TASK_ROOT", Path(__file__).resolve().parents[1]))


def execute(tmp_path: Path, payload: dict) -> dict:
    src = tmp_path / "p.json"
    dst = tmp_path / "p_out.json"
    src.write_text(json.dumps(payload), encoding="utf-8")
    sys.path.insert(0, str(ROOT))
    try:
        from lvmpool import planner
        rc = planner.main([str(src), str(dst)])
    finally:
        try:
            sys.path.remove(str(ROOT))
        except ValueError:
            pass
    assert rc == 0
    return json.loads(dst.read_text(encoding="utf-8"))


def vol(name, prov, alloc=0, snapshot_of=None):
    return {
        "name": name,
        "provisioned_pe": prov,
        "allocated_pe": alloc,
        "snapshot_of": snapshot_of,
    }


def make(operations, volumes=None, size=10000, meta=100, policy="block", min_free_meta=10):
    return {
        "pool": {"size_pe": size, "metadata_size_pe": meta},
        "policy": {"overcommit": policy, "min_free_metadata_pe": min_free_meta},
        "volumes": list(volumes or []),
        "operations": list(operations),
    }


def test_output_shape(tmp_path: Path) -> None:
    out = execute(tmp_path, make([]))
    assert set(out) == {"applied", "final_state", "errors", "valid"}
    assert set(out["final_state"]) == {"volumes", "pool_provisioned_pe", "pool_allocated_pe", "overcommit_pe"}


def test_trivial_create_succeeds(tmp_path: Path) -> None:
    out = execute(tmp_path, make([{"op": "create", "name": "lv1", "provisioned_pe": 1000, "at": 1}]))
    [a] = out["applied"]
    assert a["status"] == "ok"
    assert out["final_state"]["volumes"] == [vol("lv1", 1000, 0)]


def test_block_policy_refuses_overcommit(tmp_path: Path) -> None:
    out = execute(tmp_path, make(
        [{"op": "create", "name": "huge", "provisioned_pe": 999999, "at": 1}],
        size=5000, policy="block",
    ))
    [a] = out["applied"]
    assert a["status"] == "blocked"
    assert any(e["kind"] == "overcommit_blocked" for e in out["errors"])


def test_allow_policy_applies_overcommit(tmp_path: Path) -> None:
    out = execute(tmp_path, make(
        [{"op": "create", "name": "huge", "provisioned_pe": 9999, "at": 1}],
        size=5000, policy="allow",
    ))
    [a] = out["applied"]
    assert a["status"] == "ok"
    assert out["final_state"]["pool_provisioned_pe"] == 9999
    assert out["final_state"]["overcommit_pe"] == 9999 - 5000


def test_snapshot_copies_provisioned_and_zeros_allocated(tmp_path: Path) -> None:
    out = execute(tmp_path, make(
        [{"op": "snapshot", "name": "snap1", "source": "lv1", "at": 1}],
        volumes=[vol("lv1", 5000, 1500)],
    ))
    names = {v["name"]: v for v in out["final_state"]["volumes"]}
    assert names["snap1"]["provisioned_pe"] == 5000
    assert names["snap1"]["allocated_pe"] == 0
    assert names["snap1"]["snapshot_of"] == "lv1"


def test_snapshot_of_snapshot_is_rejected(tmp_path: Path) -> None:
    out = execute(tmp_path, make(
        [{"op": "snapshot", "name": "snap2", "source": "snap1", "at": 1}],
        volumes=[vol("lv1", 5000), vol("snap1", 5000, snapshot_of="lv1")],
    ))
    [a] = out["applied"]
    assert a["status"] == "blocked"
    assert any(e["kind"] == "snapshot_of_snapshot" for e in out["errors"])


def test_write_bumps_allocated(tmp_path: Path) -> None:
    out = execute(tmp_path, make(
        [{"op": "write", "name": "lv1", "additional_pe": 500, "at": 1}],
        volumes=[vol("lv1", 5000, 1000)],
    ))
    [v] = out["final_state"]["volumes"]
    assert v["allocated_pe"] == 1500


def test_write_that_would_overflow_pool_is_blocked(tmp_path: Path) -> None:
    out = execute(tmp_path, make(
        [{"op": "write", "name": "lv1", "additional_pe": 99999, "at": 1}],
        volumes=[vol("lv1", 100000, 4000)],
        size=5000,
    ))
    [a] = out["applied"]
    assert a["status"] == "blocked"
    assert any(e["kind"] == "allocated_exceeds_pool" for e in out["errors"])
    [v] = out["final_state"]["volumes"]
    # Allocated unchanged (no partial application)
    assert v["allocated_pe"] == 4000


def test_delete_with_snapshot_dependency_is_blocked(tmp_path: Path) -> None:
    out = execute(tmp_path, make(
        [{"op": "delete", "name": "lv1", "at": 1}],
        volumes=[vol("lv1", 5000), vol("snap1", 5000, snapshot_of="lv1")],
    ))
    [a] = out["applied"]
    assert a["status"] == "blocked"
    assert any(e["kind"] == "snapshot_dependency" for e in out["errors"])


def test_delete_after_snapshot_removal_succeeds(tmp_path: Path) -> None:
    out = execute(tmp_path, make([
        {"op": "delete", "name": "snap1", "at": 1},
        {"op": "delete", "name": "lv1", "at": 2},
    ], volumes=[vol("lv1", 5000), vol("snap1", 5000, snapshot_of="lv1")]))
    statuses = [a["status"] for a in out["applied"]]
    assert statuses == ["ok", "ok"]
    assert out["final_state"]["volumes"] == []


def test_duplicate_volume_name_on_create_is_blocked(tmp_path: Path) -> None:
    out = execute(tmp_path, make(
        [{"op": "create", "name": "lv1", "provisioned_pe": 100, "at": 1}],
        volumes=[vol("lv1", 50)],
    ))
    [a] = out["applied"]
    assert a["status"] == "blocked"
    assert any(e["kind"] == "duplicate_volume_name" for e in out["errors"])


def test_final_state_volumes_ordered_by_name(tmp_path: Path) -> None:
    out = execute(tmp_path, make(
        [{"op": "create", "name": "zeta", "provisioned_pe": 100, "at": 1},
         {"op": "create", "name": "alpha", "provisioned_pe": 100, "at": 2}],
    ))
    names = [v["name"] for v in out["final_state"]["volumes"]]
    assert names == ["alpha", "zeta"]
