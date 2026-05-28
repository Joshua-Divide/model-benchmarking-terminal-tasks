# harbor-task bgp-route-leak-auditor
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(os.environ.get("TASK_ROOT", Path(__file__).resolve().parents[1]))


def invoke(tmp_path: Path, payload: dict) -> dict:
    src = tmp_path / "rib.json"
    dst = tmp_path / "audit.json"
    src.write_text(json.dumps(payload), encoding="utf-8")
    sys.path.insert(0, str(ROOT))
    try:
        from bgpaudit import audit

        rc = audit.main([str(src), str(dst)])
    finally:
        try:
            sys.path.remove(str(ROOT))
        except ValueError:
            pass
    assert rc == 0, f"exit code {rc}"
    assert dst.exists()
    return json.loads(dst.read_text(encoding="utf-8"))


def invoke_cli(tmp_path: Path, payload: dict) -> tuple[int, dict | None]:
    src = tmp_path / "rib.json"
    dst = tmp_path / "audit.json"
    src.write_text(json.dumps(payload), encoding="utf-8")
    env = dict(os.environ)
    env["PYTHONPATH"] = str(ROOT)
    completed = subprocess.run(
        [sys.executable, "-m", "bgpaudit.audit", str(src), str(dst)],
        cwd=ROOT,
        env=env,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    if completed.returncode != 0:
        return completed.returncode, None
    return completed.returncode, json.loads(dst.read_text(encoding="utf-8"))


def pc(provider: str, customer: str) -> dict:
    return {"provider": provider, "customer": customer}


def pp(a: str, b: str) -> dict:
    return {"peer_a": a, "peer_b": b}


def ann(aid: str, as_path: list[str], prefix: str = "10.0.0.0/24") -> dict:
    return {"id": aid, "prefix": prefix, "origin": as_path[0], "as_path": as_path}


def test_cli_writes_exact_top_level_keys_and_zero_announcements(tmp_path: Path) -> None:
    rc, data = invoke_cli(tmp_path, {"as_relationships": [], "announcements": []})
    assert rc == 0
    assert set(data) == {"valid", "violations", "summary"}
    assert data["summary"]["violations_by_kind"] == {
        "valley": 0,
        "as_loop": 0,
        "bad_origin": 0,
        "unknown_link": 0,
    }
    assert data["summary"]["announcement_count"] == 0
    assert data["summary"]["valid_count"] == 0


def test_canonical_uphill_then_downhill_is_valid(tmp_path: Path) -> None:
    # A -> B is up (A customer of B), B -> C is down (B provider of C)
    payload = {
        "as_relationships": [pc("AS_TOP", "AS_LEAF1"), pc("AS_TOP", "AS_LEAF2")],
        "announcements": [ann("a", ["AS_LEAF1", "AS_TOP", "AS_LEAF2"])],
    }
    data = invoke(tmp_path, payload)
    assert [v["id"] for v in data["valid"]] == ["a"]
    assert data["valid"][0]["pattern"] == "up*peer?down*"
    assert data["violations"] == []


def test_peer_at_top_of_path_is_valid(tmp_path: Path) -> None:
    # A -> B up, B -> C peer, C -> D down
    payload = {
        "as_relationships": [
            pc("AS_B", "AS_A"),
            pp("AS_B", "AS_C"),
            pc("AS_C", "AS_D"),
        ],
        "announcements": [ann("ok", ["AS_A", "AS_B", "AS_C", "AS_D"])],
    }
    data = invoke(tmp_path, payload)
    assert [v["id"] for v in data["valid"]] == ["ok"]
    assert data["summary"]["valid_count"] == 1


def test_down_then_up_is_a_valley_at_correct_hop_index(tmp_path: Path) -> None:
    # AS1 -> AS2 down, AS2 -> AS3 up
    payload = {
        "as_relationships": [pc("AS1", "AS2"), pc("AS3", "AS2")],
        "announcements": [ann("v", ["AS1", "AS2", "AS3"])],
    }
    data = invoke(tmp_path, payload)
    assert data["violations"] == [
        {"id": "v", "kind": "valley", "hop_index": 1, "detail": "down_then_up"}
    ]


def test_peer_then_peer_is_a_valley(tmp_path: Path) -> None:
    payload = {
        "as_relationships": [pp("AS1", "AS2"), pp("AS2", "AS3")],
        "announcements": [ann("v", ["AS1", "AS2", "AS3"])],
    }
    data = invoke(tmp_path, payload)
    assert data["violations"][0]["kind"] == "valley"
    assert data["violations"][0]["detail"] == "peer_then_peer"
    assert data["violations"][0]["hop_index"] == 1


def test_peer_then_down_then_peer_is_a_valley_at_third_edge(tmp_path: Path) -> None:
    # peer, down, peer  ->  DOWN sees peer at idx 2 -> down_then_peer
    payload = {
        "as_relationships": [
            pp("AS1", "AS2"),
            pc("AS2", "AS3"),
            pp("AS3", "AS4"),
        ],
        "announcements": [ann("v", ["AS1", "AS2", "AS3", "AS4"])],
    }
    data = invoke(tmp_path, payload)
    assert data["violations"] == [
        {"id": "v", "kind": "valley", "hop_index": 2, "detail": "down_then_peer"}
    ]


def test_as_loop_is_reported_at_first_repeat_index(tmp_path: Path) -> None:
    payload = {
        "as_relationships": [pc("AS2", "AS1"), pc("AS3", "AS2")],
        "announcements": [ann("loop", ["AS1", "AS2", "AS3", "AS2"])],
    }
    data = invoke(tmp_path, payload)
    assert data["violations"] == [
        {"id": "loop", "kind": "as_loop", "hop_index": 3, "detail": "AS2"}
    ]


def test_unknown_link_is_reported_before_valley(tmp_path: Path) -> None:
    # AS1 -> AS2 down, then AS2 -> AS9 unknown.  Even though down-then-something
    # might create a valley downstream, the unknown edge comes first by priority.
    payload = {
        "as_relationships": [pc("AS1", "AS2")],
        "announcements": [ann("u", ["AS1", "AS2", "AS9"])],
    }
    data = invoke(tmp_path, payload)
    assert data["violations"][0]["kind"] == "unknown_link"
    assert data["violations"][0]["hop_index"] == 1
    assert data["violations"][0]["detail"] == "AS2->AS9"


def test_bad_origin_is_detected_first_and_takes_precedence_over_loop(tmp_path: Path) -> None:
    payload = {
        "as_relationships": [pc("AS2", "AS1")],
        "announcements": [
            {
                "id": "bo",
                "prefix": "10.0.0.0/24",
                "origin": "AS2",
                "as_path": ["AS1", "AS2", "AS1"],
            }
        ],
    }
    data = invoke(tmp_path, payload)
    assert data["violations"] == [
        {"id": "bo", "kind": "bad_origin", "hop_index": 0, "detail": "origin_mismatch"}
    ]


def test_contradictory_relationship_makes_cli_exit_nonzero(tmp_path: Path) -> None:
    payload = {
        "as_relationships": [pc("AS1", "AS2"), pp("AS1", "AS2")],
        "announcements": [ann("x", ["AS1", "AS2"])],
    }
    rc, data = invoke_cli(tmp_path, payload)
    assert rc == 2
    assert data is None


def test_order_of_valid_and_violations_follows_input_order(tmp_path: Path) -> None:
    payload = {
        "as_relationships": [pc("AS2", "AS1"), pc("AS2", "AS3")],
        "announcements": [
            ann("ok", ["AS1", "AS2"]),
            ann("v1", ["AS1", "AS2", "AS3"][::-1]),  # AS3, AS2, AS1: down, down (valid)
            ann("vbad", ["AS3", "AS2", "AS1", "AS2"]),  # ends with loop on AS2
        ],
    }
    data = invoke(tmp_path, payload)
    assert [v["id"] for v in data["valid"]] == ["ok", "v1"]
    assert [v["id"] for v in data["violations"]] == ["vbad"]
    assert data["violations"][0]["kind"] == "as_loop"
    assert data["summary"] == {
        "announcement_count": 3,
        "valid_count": 2,
        "violation_count": 1,
        "violations_by_kind": {"valley": 0, "as_loop": 1, "bad_origin": 0, "unknown_link": 0},
    }


def test_single_as_path_is_valid_when_origin_matches(tmp_path: Path) -> None:
    payload = {
        "as_relationships": [],
        "announcements": [
            {"id": "solo", "prefix": "10.0.0.0/24", "origin": "AS9", "as_path": ["AS9"]}
        ],
    }
    data = invoke(tmp_path, payload)
    assert data["valid"] == [
        {"id": "solo", "prefix": "10.0.0.0/24", "as_path": ["AS9"], "pattern": "up*peer?down*"}
    ]
