# harbor-task ospf-area-summarizer
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(os.environ.get("TASK_ROOT", Path(__file__).resolve().parents[1]))


def compute(tmp_path: Path, payload: dict) -> dict:
    src = tmp_path / "o.json"
    dst = tmp_path / "o_out.json"
    src.write_text(json.dumps(payload), encoding="utf-8")
    sys.path.insert(0, str(ROOT))
    try:
        from ospfsum import route
        rc = route.main([str(src), str(dst)])
    finally:
        try:
            sys.path.remove(str(ROOT))
        except ValueError:
            pass
    assert rc == 0
    return json.loads(dst.read_text(encoding="utf-8"))


def area(id_, backbone=False):
    return {"id": id_, "is_backbone": backbone}


def router(id_, areas):
    return {"id": id_, "areas": list(areas)}


def rt(prefix, area_, via, cost, type_="intra-area"):
    return {"prefix": prefix, "area": area_, "via_router": via, "cost": cost, "type": type_}


def smry(area_, abr, prefix, metric):
    return {"area": area_, "abr": abr, "prefix": prefix, "metric": metric}


def topology(routers, routes, summaries=None, areas=None):
    return {
        "areas": list(areas or [area("0.0.0.0", True), area("0.0.0.1")]),
        "routers": list(routers),
        "routes": list(routes),
        "summaries": list(summaries or []),
    }


def test_output_shape(tmp_path: Path) -> None:
    out = compute(tmp_path, topology([router("R1", ["0.0.0.0", "0.0.0.1"])], []))
    assert set(out) == {"routing_table", "summaries_emitted", "errors", "valid"}


def test_single_intra_area_route_passes_through(tmp_path: Path) -> None:
    out = compute(tmp_path, topology(
        [router("R1", ["0.0.0.0", "0.0.0.1"])],
        [rt("10.0.0.0/24", "0.0.0.1", "R1", 5)],
    ))
    [r] = out["routing_table"]
    assert r["prefix"] == "10.0.0.0/24"
    assert r["type"] == "intra-area"


def test_summary_collapses_two_routes_into_one(tmp_path: Path) -> None:
    out = compute(tmp_path, topology(
        [router("R1", ["0.0.0.0", "0.0.0.1"])],
        [rt("10.0.0.0/24", "0.0.0.1", "R1", 5),
         rt("10.0.1.0/24", "0.0.0.1", "R1", 7)],
        summaries=[smry("0.0.0.1", "R1", "10.0.0.0/22", 9)],
    ))
    prefixes = {r["prefix"]: r for r in out["routing_table"]}
    assert "10.0.0.0/22" in prefixes
    assert prefixes["10.0.0.0/22"]["type"] == "summary"
    assert prefixes["10.0.0.0/22"]["cost"] == 9


def test_intra_area_beats_covering_summary_on_type(tmp_path: Path) -> None:
    out = compute(tmp_path, topology(
        [router("R1", ["0.0.0.0", "0.0.0.1"])],
        [rt("10.0.0.0/24", "0.0.0.1", "R1", 100)],
        summaries=[smry("0.0.0.1", "R1", "10.0.0.0/24", 1)],
    ))
    prefixes = {r["prefix"]: r for r in out["routing_table"]}
    # Both prefixes (10.0.0.0/24 and 10.0.0.0/24 as summary) — but they are the same
    # The intra-area one should win at that prefix
    assert prefixes["10.0.0.0/24"]["type"] == "intra-area"


def test_intra_area_beats_external_at_higher_cost(tmp_path: Path) -> None:
    out = compute(tmp_path, topology(
        [router("R1", ["0.0.0.0", "0.0.0.1"])],
        [rt("10.0.0.0/24", "0.0.0.1", "R1", 100),
         rt("10.0.0.0/24", "0.0.0.0", "R1", 1, type_="external")],
    ))
    [r] = out["routing_table"]
    assert r["type"] == "intra-area"
    assert r["cost"] == 100


def test_cost_tiebreak_within_same_type(tmp_path: Path) -> None:
    out = compute(tmp_path, topology(
        [router("R1", ["0.0.0.0", "0.0.0.1"]), router("R2", ["0.0.0.0", "0.0.0.1"])],
        [rt("10.0.0.0/24", "0.0.0.1", "R1", 10),
         rt("10.0.0.0/24", "0.0.0.1", "R2", 3)],
    ))
    [r] = out["routing_table"]
    assert r["cost"] == 3
    assert r["via_router"] == "R2"


def test_isolated_non_backbone_area_is_an_error(tmp_path: Path) -> None:
    # area 0.0.0.1 has no router connecting to backbone 0.0.0.0
    out = compute(tmp_path, topology(
        [router("R3", ["0.0.0.1"])],
        [rt("10.0.0.0/24", "0.0.0.1", "R3", 5)],
    ))
    assert any(e["kind"] == "non_backbone_isolated" for e in out["errors"])
    assert out["routing_table"] == []


def test_summary_metric_is_independent_of_covered_routes(tmp_path: Path) -> None:
    out = compute(tmp_path, topology(
        [router("R1", ["0.0.0.0", "0.0.0.1"])],
        [rt("10.0.0.0/24", "0.0.0.1", "R1", 500),  # huge cost
         rt("10.0.1.0/24", "0.0.0.1", "R1", 500)],
        summaries=[smry("0.0.0.1", "R1", "10.0.0.0/22", 2)],
    ))
    [emit] = out["summaries_emitted"]
    assert emit["metric"] == 2
    # Summary in routing table also has metric 2
    summary_row = next(r for r in out["routing_table"] if r["type"] == "summary")
    assert summary_row["cost"] == 2


def test_external_is_not_subsumed_by_summary(tmp_path: Path) -> None:
    out = compute(tmp_path, topology(
        [router("R1", ["0.0.0.0", "0.0.0.1"])],
        [rt("10.0.0.0/24", "0.0.0.1", "R1", 5),
         rt("10.99.99.0/24", "0.0.0.0", "R1", 8, type_="external")],
        summaries=[smry("0.0.0.1", "R1", "10.0.0.0/8", 9)],
    ))
    # External 10.99.99.0/24 should remain visible despite being covered numerically
    prefixes = {r["prefix"] for r in out["routing_table"]}
    assert "10.99.99.0/24" in prefixes


def test_routing_table_ordered_by_prefix_lex(tmp_path: Path) -> None:
    out = compute(tmp_path, topology(
        [router("R1", ["0.0.0.0", "0.0.0.1"])],
        [rt("192.168.0.0/24", "0.0.0.1", "R1", 5),
         rt("10.0.0.0/24", "0.0.0.1", "R1", 5)],
    ))
    prefs = [r["prefix"] for r in out["routing_table"]]
    assert prefs == sorted(prefs)
