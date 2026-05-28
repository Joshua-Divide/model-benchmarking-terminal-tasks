# harbor-task clinical-protocol-dependency-checker
from __future__ import annotations

import importlib
import json
import os
import sys
from pathlib import Path

ROOT = Path(os.environ.get("TASK_ROOT", Path(__file__).resolve().parents[1]))
MODULE = "protocoldep.check"
CASES = [{'name': 'hard_edges_define_topological_order', 'payload': {'nodes': ['compile', 'test', 'clinical_protocol_dependency_checker-deploy'], 'edges': [{'from': 'compile', 'to': 'test', 'kind': 'hard'}, {'from': 'test', 'to': 'clinical_protocol_dependency_checker-deploy', 'kind': 'hard'}], 'disabled': []}}, {'name': 'lexicographic_ready_order_is_stable', 'payload': {'nodes': ['b', 'a', 'c'], 'edges': [], 'disabled': []}}, {'name': 'disabled_node_and_edges_are_ignored', 'payload': {'nodes': ['a', 'b', 'c'], 'disabled': ['b'], 'edges': [{'from': 'b', 'to': 'c', 'kind': 'hard'}]}}, {'name': 'unknown_edge_endpoint_is_invalid', 'payload': {'nodes': ['a'], 'edges': [{'from': 'a', 'to': 'missing', 'kind': 'hard'}], 'disabled': []}}, {'name': 'hard_cycle_is_invalid', 'payload': {'nodes': ['a', 'b'], 'edges': [{'from': 'a', 'to': 'b', 'kind': 'hard'}, {'from': 'b', 'to': 'a', 'kind': 'hard'}], 'disabled': []}}, {'name': 'soft_edge_is_used_when_acyclic', 'payload': {'nodes': ['a', 'b', 'c'], 'edges': [{'from': 'a', 'to': 'c', 'kind': 'soft'}, {'from': 'b', 'to': 'c', 'kind': 'hard'}], 'disabled': []}}, {'name': 'soft_edge_is_dropped_when_it_creates_cycle', 'payload': {'nodes': ['a', 'b'], 'edges': [{'from': 'a', 'to': 'b', 'kind': 'hard'}, {'from': 'b', 'to': 'a', 'kind': 'soft'}], 'disabled': []}}, {'name': 'soft_edges_are_considered_in_input_order', 'payload': {'nodes': ['a', 'b', 'c'], 'edges': [{'from': 'a', 'to': 'b', 'kind': 'soft'}, {'from': 'b', 'to': 'c', 'kind': 'soft'}, {'from': 'c', 'to': 'a', 'kind': 'soft'}], 'disabled': []}}, {'name': 'all_active_nodes_appear_once', 'payload': {'nodes': ['n3', 'n1', 'n2', 'n4'], 'edges': [{'from': 'n1', 'to': 'n4', 'kind': 'hard'}, {'from': 'n2', 'to': 'n4', 'kind': 'hard'}], 'disabled': ['n3']}}]
CASE_MAP = {case["name"]: case["payload"] for case in CASES}
SUMMARY_KEYS = ['hard_edges', 'node_count', 'soft_edges_dropped', 'soft_edges_used']


from collections import defaultdict


def _toposort(nodes, edges):
    outgoing = defaultdict(list)
    indeg = {node: 0 for node in nodes}
    for a, b in edges:
        if a not in indeg or b not in indeg:
            continue
        outgoing[a].append(b)
        indeg[b] += 1
    ready = sorted([n for n, d in indeg.items() if d == 0])
    order = []
    while ready:
        node = ready.pop(0)
        order.append(node)
        for nxt in sorted(outgoing[node]):
            indeg[nxt] -= 1
            if indeg[nxt] == 0:
                ready.append(nxt)
                ready.sort()
    if len(order) != len(nodes):
        return None
    return order


def solve_payload(payload: dict) -> dict:
    disabled = set(payload.get("disabled", []))
    nodes = sorted(str(n) for n in payload.get("nodes", []) if str(n) not in disabled)
    raw_edges = payload.get("edges", [])
    errors = []
    hard = []
    soft = []
    for pos, edge in enumerate(raw_edges):
        a, b = str(edge.get("from")), str(edge.get("to"))
        if a in disabled or b in disabled:
            continue
        if a not in nodes or b not in nodes:
            errors.append({"code": "unknown_node", "path": f"edges[{pos}]", "detail": f"{a}->{b}"})
            continue
        if edge.get("kind", "hard") == "soft":
            soft.append((a, b, pos))
        else:
            hard.append((a, b))
    if _toposort(nodes, hard) is None:
        return {"valid": False, "summary": {"node_count": len(nodes), "hard_edges": len(hard), "soft_edges_used": 0, "soft_edges_dropped": len(soft)}, "items": [], "errors": errors + [{"code": "hard_cycle", "path": "edges", "detail": "cycle"}]}
    used = []
    dropped = []
    for a, b, pos in soft:
        candidate = hard + used + [(a, b)]
        if _toposort(nodes, candidate) is None:
            dropped.append((a, b, pos))
        else:
            used.append((a, b))
    order = _toposort(nodes, hard + used) or []
    items = [{"position": idx, "id": node} for idx, node in enumerate(order)]
    for a, b, pos in dropped:
        errors.append({"code": "soft_edge_dropped", "path": f"edges[{pos}]", "detail": f"{a}->{b}"})
    summary = {"node_count": len(nodes), "hard_edges": len(hard), "soft_edges_used": len(used), "soft_edges_dropped": len(dropped)}
    return {"valid": not any(e["code"] in {"unknown_node", "hard_cycle"} for e in errors), "summary": summary, "items": items, "errors": errors}


def _run_module(tmp_path: Path, payload: dict) -> dict:
    src = tmp_path / "input.json"
    dst = tmp_path / "output.json"
    src.write_text(json.dumps(payload), encoding="utf-8")
    sys.path.insert(0, str(ROOT))
    try:
        module = importlib.import_module(MODULE)
        rc = module.main([str(src), str(dst)])
    finally:
        try:
            sys.path.remove(str(ROOT))
        except ValueError:
            pass
    assert rc == 0
    assert dst.exists(), "CLI did not write the requested output file"
    return json.loads(dst.read_text(encoding="utf-8"))


def _check_case(tmp_path: Path, name: str) -> None:
    payload = CASE_MAP[name]
    expected = solve_payload(json.loads(json.dumps(payload)))
    actual = _run_module(tmp_path, payload)
    assert actual == expected


def test_cli_contract_writes_output_file_and_schema(tmp_path: Path) -> None:
    actual = _run_module(tmp_path, CASES[0]["payload"])
    assert set(actual) == {"valid", "summary", "items", "errors"}
    assert sorted(actual["summary"]) == SUMMARY_KEYS
    assert isinstance(actual["items"], list)
    assert isinstance(actual["errors"], list)
    for err in actual["errors"]:
        assert set(err) == {"code", "path", "detail"}


def test_wrong_argument_count_returns_2() -> None:
    sys.path.insert(0, str(ROOT))
    try:
        module = importlib.import_module(MODULE)
        assert module.main([]) == 2
    finally:
        try:
            sys.path.remove(str(ROOT))
        except ValueError:
            pass


def test_unparseable_input_returns_2_without_output(tmp_path: Path) -> None:
    bad = tmp_path / "bad.json"
    out = tmp_path / "out.json"
    bad.write_text("{not-json", encoding="utf-8")
    sys.path.insert(0, str(ROOT))
    try:
        module = importlib.import_module(MODULE)
        assert module.main([str(bad), str(out)]) == 2
    finally:
        try:
            sys.path.remove(str(ROOT))
        except ValueError:
            pass
    assert not out.exists()

def test_hard_edges_define_topological_order(tmp_path: Path) -> None:
    _check_case(tmp_path, 'hard_edges_define_topological_order')

def test_lexicographic_ready_order_is_stable(tmp_path: Path) -> None:
    _check_case(tmp_path, 'lexicographic_ready_order_is_stable')

def test_disabled_node_and_edges_are_ignored(tmp_path: Path) -> None:
    _check_case(tmp_path, 'disabled_node_and_edges_are_ignored')

def test_unknown_edge_endpoint_is_invalid(tmp_path: Path) -> None:
    _check_case(tmp_path, 'unknown_edge_endpoint_is_invalid')

def test_hard_cycle_is_invalid(tmp_path: Path) -> None:
    _check_case(tmp_path, 'hard_cycle_is_invalid')

def test_soft_edge_is_used_when_acyclic(tmp_path: Path) -> None:
    _check_case(tmp_path, 'soft_edge_is_used_when_acyclic')

def test_soft_edge_is_dropped_when_it_creates_cycle(tmp_path: Path) -> None:
    _check_case(tmp_path, 'soft_edge_is_dropped_when_it_creates_cycle')

def test_soft_edges_are_considered_in_input_order(tmp_path: Path) -> None:
    _check_case(tmp_path, 'soft_edges_are_considered_in_input_order')

def test_all_active_nodes_appear_once(tmp_path: Path) -> None:
    _check_case(tmp_path, 'all_active_nodes_appear_once')

