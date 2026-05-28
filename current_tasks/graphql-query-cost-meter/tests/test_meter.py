# harbor-task graphql-query-cost-meter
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
        from gqlcost import meter

        rc = meter.main([str(src), str(dst)])
    finally:
        try:
            sys.path.remove(str(ROOT))
        except ValueError:
            pass
    assert rc == 0, f"exit code {rc}"
    return json.loads(dst.read_text(encoding="utf-8"))


def f(type_: str, cost: int, list_: bool = False, multiplier_arg: str | None = None) -> dict:
    return {"type": type_, "cost": cost, "list": list_, "multiplier_arg": multiplier_arg}


def build_schema() -> dict:
    return {
        "types": {
            "Query": {
                "kind": "object",
                "fields": {
                    "user": f("User", 5),
                    "users": f("User", 10, list_=True, multiplier_arg="limit"),
                    "stats": f("Stats", 4),
                },
            },
            "User": {
                "kind": "object",
                "fields": {
                    "id": f("ID", 1),
                    "name": f("String", 1),
                    "posts": f("Post", 3, list_=True, multiplier_arg="first"),
                },
            },
            "Post": {"kind": "object", "fields": {"title": f("String", 1), "body": f("String", 2)}},
            "Stats": {"kind": "object", "fields": {"count": f("Int", 1)}},
        }
    }


def query(selection, fragments=None, depth_cap=10) -> dict:
    return {
        "schema": build_schema(),
        "query": {
            "operation": "query",
            "depth_cap": depth_cap,
            "selection": selection,
            "fragments": fragments or {},
        },
    }


def field(name, args=None, alias=None, selections=None):
    return {"name": name, "args": args or {}, "alias": alias, "selections": selections or []}


def test_schema_top_level_keys(tmp_path: Path) -> None:
    out = run(tmp_path, query([field("stats", selections=[field("count")])]))
    assert set(out) == {"valid", "total_cost", "max_depth", "field_costs", "errors"}


def test_single_scalar_query_has_expected_cost_and_depth(tmp_path: Path) -> None:
    out = run(tmp_path, query([field("stats", selections=[field("count")])]))
    assert out["valid"] is True
    # stats cost = 4 + (count = 1) = 5
    assert out["total_cost"] == 5
    assert out["max_depth"] == 2


def test_list_field_multiplies_subtree(tmp_path: Path) -> None:
    sel = [field("users", args={"limit": 3}, selections=[field("id"), field("name")])]
    out = run(tmp_path, query(sel))
    # users base cost 10, multiplier 3.  Own cost = 10 * 3 = 30.  Children: id(1)*3 + name(1)*3 = 6.
    assert out["valid"] is True
    assert out["total_cost"] == 30 + 6


def test_nested_lists_multiply_compoundly(tmp_path: Path) -> None:
    sel = [
        field(
            "users",
            args={"limit": 5},
            selections=[
                field("id"),
                field("posts", args={"first": 4}, selections=[field("title")]),
            ],
        )
    ]
    out = run(tmp_path, query(sel))
    # users own: 10*5 = 50
    # id under users: 1*5 = 5
    # posts under users: 3 * 5 * 4 = 60
    # title under posts: 1 * 5 * 4 = 20
    assert out["valid"] is True
    assert out["total_cost"] == 50 + 5 + 60 + 20


def test_alias_changes_field_path(tmp_path: Path) -> None:
    sel = [field("users", args={"limit": 2}, alias="people", selections=[field("id")])]
    out = run(tmp_path, query(sel))
    paths = [entry["path"] for entry in out["field_costs"]]
    assert paths == ["people", "people.id"]


def test_fragment_expansion(tmp_path: Path) -> None:
    sel = [
        field(
            "users",
            args={"limit": 2},
            selections=[field("id"), {"fragment_spread": "userBody"}],
        )
    ]
    frags = {
        "userBody": {
            "on": "User",
            "selections": [field("name")],
        }
    }
    out = run(tmp_path, query(sel, fragments=frags))
    # users:10*2=20, id:1*2=2, name:1*2=2  -> 24
    assert out["valid"] is True
    assert out["total_cost"] == 24
    assert any(e["path"] == "users.name" for e in out["field_costs"])


def test_fragment_cycle_is_detected(tmp_path: Path) -> None:
    sel = [field("user", selections=[{"fragment_spread": "A"}])]
    frags = {
        "A": {"on": "User", "selections": [{"fragment_spread": "B"}]},
        "B": {"on": "User", "selections": [{"fragment_spread": "A"}]},
    }
    out = run(tmp_path, query(sel, fragments=frags))
    assert any(e["kind"] == "fragment_cycle" for e in out["errors"])


def test_unknown_field_is_an_error(tmp_path: Path) -> None:
    sel = [field("user", selections=[field("totallyMissing")])]
    out = run(tmp_path, query(sel))
    kinds = {e["kind"] for e in out["errors"]}
    assert "unknown_field" in kinds
    assert out["valid"] is False


def test_missing_multiplier_error(tmp_path: Path) -> None:
    sel = [field("users", args={}, selections=[field("id")])]
    out = run(tmp_path, query(sel))
    assert any(e["kind"] == "missing_multiplier" for e in out["errors"])


def test_depth_cap_blocks_deeper_recursion(tmp_path: Path) -> None:
    sel = [
        field(
            "users",
            args={"limit": 1},
            selections=[field("posts", args={"first": 1}, selections=[field("title")])],
        )
    ]
    out = run(tmp_path, query(sel, depth_cap=2))
    # depth_cap = 2 means we allow up to depth 2.  posts is at depth 2 (under users),
    # title would be at depth 3 -> depth_exceeded.
    assert any(e["kind"] == "depth_exceeded" for e in out["errors"])


def test_fragment_type_mismatch(tmp_path: Path) -> None:
    sel = [field("user", selections=[{"fragment_spread": "P"}])]
    frags = {"P": {"on": "Post", "selections": [field("title")]}}
    out = run(tmp_path, query(sel, fragments=frags))
    assert any(e["kind"] == "fragment_type_mismatch" for e in out["errors"])


def test_field_costs_are_in_traversal_order(tmp_path: Path) -> None:
    sel = [
        field(
            "users",
            args={"limit": 2},
            selections=[field("id"), field("posts", args={"first": 3}, selections=[field("title"), field("body")])],
        ),
        field("stats", selections=[field("count")]),
    ]
    out = run(tmp_path, query(sel))
    paths = [entry["path"] for entry in out["field_costs"]]
    assert paths == [
        "users",
        "users.id",
        "users.posts",
        "users.posts.title",
        "users.posts.body",
        "stats",
        "stats.count",
    ]
