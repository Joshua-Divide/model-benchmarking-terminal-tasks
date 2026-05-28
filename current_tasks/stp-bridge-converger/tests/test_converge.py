# harbor-task stp-bridge-converger
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(os.environ.get("TASK_ROOT", Path(__file__).resolve().parents[1]))


def run(tmp_path: Path, topology: dict) -> dict:
    src = tmp_path / "topo.json"
    dst = tmp_path / "state.json"
    src.write_text(json.dumps(topology), encoding="utf-8")
    sys.path.insert(0, str(ROOT))
    try:
        from stpconverge import converge

        rc = converge.main([str(src), str(dst)])
    finally:
        try:
            sys.path.remove(str(ROOT))
        except ValueError:
            pass
    assert rc == 0, f"exit code {rc}"
    return json.loads(dst.read_text(encoding="utf-8"))


def run_cli(tmp_path: Path, topology: dict) -> tuple[int, dict | None]:
    src = tmp_path / "topo.json"
    dst = tmp_path / "state.json"
    src.write_text(json.dumps(topology), encoding="utf-8")
    env = dict(os.environ)
    env["PYTHONPATH"] = str(ROOT)
    proc = subprocess.run(
        [sys.executable, "-m", "stpconverge.converge", str(src), str(dst)],
        cwd=ROOT,
        env=env,
        text=True,
        capture_output=True,
    )
    if proc.returncode != 0:
        return proc.returncode, None
    return proc.returncode, json.loads(dst.read_text(encoding="utf-8"))


def bridge(bid: str, priority: int, mac: str, ports: list[tuple[int, int]]) -> dict:
    return {
        "id": bid,
        "priority": priority,
        "mac": mac,
        "ports": [{"port_id": pid, "cost": cost} for pid, cost in ports],
    }


def link(a_bid: str, a_port: int, b_bid: str, b_port: int) -> dict:
    return {
        "a": {"bridge_id": a_bid, "port_id": a_port},
        "b": {"bridge_id": b_bid, "port_id": b_port},
    }


def port_state(state: dict, bid: str, pid: int) -> dict:
    for p in state["ports"]:
        if p["bridge_id"] == bid and p["port_id"] == pid:
            return p
    raise AssertionError(f"missing port {bid}/{pid}")


def bridge_state(state: dict, bid: str) -> dict:
    for b in state["bridges"]:
        if b["bridge_id"] == bid:
            return b
    raise AssertionError(f"missing bridge {bid}")


def test_schema_top_level_keys_and_single_bridge_baseline(tmp_path: Path) -> None:
    topo = {"bridges": [bridge("B1", 32768, "00:00:00:00:00:01", [(1, 4)])], "links": []}
    out = run(tmp_path, topo)
    assert set(out) == {"root_bridge_id", "bridges", "ports"}
    assert out["root_bridge_id"] == "B1"
    assert out["bridges"] == [{"bridge_id": "B1", "root_path_cost": 0, "root_port": None}]
    assert port_state(out, "B1", 1)["role"] == "disabled"
    assert port_state(out, "B1", 1)["state"] == "disabled"


def test_root_election_uses_lowest_priority(tmp_path: Path) -> None:
    topo = {
        "bridges": [
            bridge("HIGH", 100, "00:00:00:00:00:0a", [(1, 4)]),
            bridge("LOW", 50, "ff:ff:ff:ff:ff:fe", [(1, 4)]),
        ],
        "links": [link("HIGH", 1, "LOW", 1)],
    }
    out = run(tmp_path, topo)
    assert out["root_bridge_id"] == "LOW"
    assert bridge_state(out, "LOW")["root_path_cost"] == 0
    assert port_state(out, "LOW", 1)["role"] == "designated"
    assert port_state(out, "HIGH", 1)["role"] == "root"


def test_priority_then_mac_breaks_tie(tmp_path: Path) -> None:
    # equal priority, mac "aa:..." vs "00:..." -> 00 wins
    topo = {
        "bridges": [
            bridge("B1", 100, "aa:bb:cc:dd:ee:ff", [(1, 4)]),
            bridge("B2", 100, "00:11:22:33:44:55", [(1, 4)]),
        ],
        "links": [link("B1", 1, "B2", 1)],
    }
    out = run(tmp_path, topo)
    assert out["root_bridge_id"] == "B2"


def test_root_path_cost_uses_receiving_port_cost(tmp_path: Path) -> None:
    # ROOT - A - B with asymmetric port costs
    topo = {
        "bridges": [
            bridge("R", 1, "00:00:00:00:00:01", [(1, 1)]),
            bridge("A", 10, "00:00:00:00:00:02", [(1, 10), (2, 20)]),
            bridge("B", 20, "00:00:00:00:00:03", [(1, 5)]),
        ],
        "links": [link("R", 1, "A", 1), link("A", 2, "B", 1)],
    }
    out = run(tmp_path, topo)
    assert bridge_state(out, "A")["root_path_cost"] == 10
    assert bridge_state(out, "B")["root_path_cost"] == 15


def test_sender_bridge_id_tiebreak_when_costs_equal(tmp_path: Path) -> None:
    # X has two equal-cost paths to root through different parents.  The parent
    # with the lower bridge id should win the root-port election on X.
    topo = {
        "bridges": [
            bridge("R", 1, "00:00:00:00:00:01", [(1, 1), (2, 1)]),
            bridge("A_HIGH", 100, "00:00:00:00:00:aa", [(1, 1), (2, 5)]),
            bridge("A_LOW", 100, "00:00:00:00:00:0a", [(1, 1), (2, 5)]),
            bridge("X", 200, "00:00:00:00:00:ff", [(1, 5), (2, 5)]),
        ],
        "links": [
            link("R", 1, "A_HIGH", 1),
            link("R", 2, "A_LOW", 1),
            link("A_HIGH", 2, "X", 1),
            link("A_LOW", 2, "X", 2),
        ],
    }
    out = run(tmp_path, topo)
    # both candidates have advertised cost = 1+5 = 6; sender bridge id A_LOW < A_HIGH
    assert bridge_state(out, "X")["root_port"] == 2
    assert port_state(out, "X", 2)["role"] == "root"
    assert port_state(out, "X", 1)["role"] == "blocked"


def test_sender_port_id_tiebreak_when_two_links_to_same_neighbour(tmp_path: Path) -> None:
    # Two parallel links between R and X.  Both link ports on X have cost 5 and
    # both link ports on R have equal advertised cost; the lower sender port id
    # on R should win as root.
    topo = {
        "bridges": [
            bridge("R", 1, "00:00:00:00:00:01", [(7, 1), (3, 1)]),
            bridge("X", 100, "00:00:00:00:00:02", [(1, 5), (2, 5)]),
        ],
        "links": [link("R", 7, "X", 1), link("R", 3, "X", 2)],
    }
    out = run(tmp_path, topo)
    # advertised cost on both X ports = 5 (R's cost 0 + X's port cost 5).
    # sender bridge id is the same (R).  sender port id on R: 3 < 7, so X.2 wins.
    assert bridge_state(out, "X")["root_port"] == 2


def test_designated_decided_by_lower_root_path_cost(tmp_path: Path) -> None:
    # Triangle R-A-B-R where the long way through A has higher cost than the
    # direct R-B link.  On the A-B link, A's advertised cost > B's, so B is
    # the designated side and A.linkport is blocked.
    topo = {
        "bridges": [
            bridge("R", 1, "00:00:00:00:00:01", [(1, 1), (2, 1)]),
            bridge("A", 10, "00:00:00:00:00:02", [(1, 100), (2, 100)]),
            bridge("B", 20, "00:00:00:00:00:03", [(1, 1), (2, 1)]),
        ],
        "links": [link("R", 1, "A", 1), link("R", 2, "B", 1), link("A", 2, "B", 2)],
    }
    out = run(tmp_path, topo)
    assert bridge_state(out, "A")["root_path_cost"] == 100
    assert bridge_state(out, "B")["root_path_cost"] == 1
    assert port_state(out, "A", 2)["role"] == "blocked"
    assert port_state(out, "B", 2)["role"] == "designated"


def test_port_not_in_any_link_is_disabled(tmp_path: Path) -> None:
    topo = {
        "bridges": [
            bridge("R", 1, "00:00:00:00:00:01", [(1, 4), (99, 4)]),
            bridge("X", 10, "00:00:00:00:00:02", [(1, 4)]),
        ],
        "links": [link("R", 1, "X", 1)],
    }
    out = run(tmp_path, topo)
    assert port_state(out, "R", 99)["role"] == "disabled"
    assert port_state(out, "R", 99)["state"] == "disabled"
    assert port_state(out, "R", 1)["role"] == "designated"


def test_bridges_and_ports_are_ordered(tmp_path: Path) -> None:
    topo = {
        "bridges": [
            bridge("Z", 200, "ff:00:00:00:00:00", [(2, 4), (1, 4)]),
            bridge("A", 100, "aa:00:00:00:00:00", [(2, 4), (1, 4)]),
            bridge("M", 100, "00:11:00:00:00:00", [(1, 4)]),
        ],
        "links": [link("Z", 1, "A", 1), link("A", 2, "M", 1)],
    }
    out = run(tmp_path, topo)
    # bridge order is by (priority, mac): M(100,00:11), A(100,aa:00), Z(200,ff:00)
    assert [b["bridge_id"] for b in out["bridges"]] == ["M", "A", "Z"]
    # within Z, ports listed in port_id ascending order: 1, 2
    z_ports = [p["port_id"] for p in out["ports"] if p["bridge_id"] == "Z"]
    assert z_ports == [1, 2]


def test_self_link_exit_status_2(tmp_path: Path) -> None:
    topo = {
        "bridges": [bridge("R", 1, "00:00:00:00:00:01", [(1, 4), (2, 4)])],
        "links": [link("R", 1, "R", 2)],
    }
    rc, data = run_cli(tmp_path, topo)
    assert rc == 2
    assert data is None


def test_duplicate_port_link_exit_status_2(tmp_path: Path) -> None:
    topo = {
        "bridges": [
            bridge("R", 1, "00:00:00:00:00:01", [(1, 4)]),
            bridge("X", 10, "00:00:00:00:00:02", [(1, 4)]),
            bridge("Y", 20, "00:00:00:00:00:03", [(1, 4)]),
        ],
        "links": [link("R", 1, "X", 1), link("R", 1, "Y", 1)],
    }
    rc, data = run_cli(tmp_path, topo)
    assert rc == 2
    assert data is None


def test_disconnected_graph_exit_status_2(tmp_path: Path) -> None:
    topo = {
        "bridges": [
            bridge("R", 1, "00:00:00:00:00:01", [(1, 4)]),
            bridge("X", 10, "00:00:00:00:00:02", [(1, 4)]),
            bridge("Y", 20, "00:00:00:00:00:03", [(1, 4)]),
            bridge("Z", 30, "00:00:00:00:00:04", [(1, 4)]),
        ],
        "links": [link("R", 1, "X", 1), link("Y", 1, "Z", 1)],
    }
    rc, data = run_cli(tmp_path, topo)
    assert rc == 2
    assert data is None
