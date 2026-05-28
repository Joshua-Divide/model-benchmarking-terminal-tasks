# harbor-task prometheus-alert-router
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(os.environ.get("TASK_ROOT", Path(__file__).resolve().parents[1]))


def fire(tmp_path: Path, payload: dict) -> dict:
    src = tmp_path / "p.json"
    dst = tmp_path / "p_out.json"
    src.write_text(json.dumps(payload), encoding="utf-8")
    sys.path.insert(0, str(ROOT))
    try:
        from alertroute import router
        rc = router.main([str(src), str(dst)])
    finally:
        try:
            sys.path.remove(str(ROOT))
        except ValueError:
            pass
    assert rc == 0
    return json.loads(dst.read_text(encoding="utf-8"))


def route(receiver, matchers=None, group_by=None, cont=False, routes=None):
    out = {
        "receiver": receiver,
        "matchers": dict(matchers or {}),
        "continue": cont,
        "routes": list(routes or []),
    }
    if group_by is not None:
        out["group_by"] = list(group_by)
    return out


def alert(aid, labels):
    return {"id": aid, "labels": dict(labels)}


def root_tree(routes=None, group_by=("alertname",)):
    return {
        "receiver": "default",
        "matchers": {},
        "group_by": list(group_by),
        "continue": False,
        "routes": list(routes or []),
    }


def envelope(tree, alerts, inhibit_rules=None):
    return {
        "tree": tree,
        "inhibit_rules": list(inhibit_rules or []),
        "alerts": list(alerts),
    }


def test_output_shape(tmp_path: Path) -> None:
    out = fire(tmp_path, envelope(root_tree(), []))
    assert set(out) == {"routed", "inhibited", "errors", "valid"}


def test_unmatched_alert_falls_back_to_root_receiver(tmp_path: Path) -> None:
    out = fire(tmp_path, envelope(root_tree(), [alert("a1", {"alertname": "X"})]))
    assert out["routed"][0]["receiver"] == "default"
    assert out["routed"][0]["alerts"] == ["a1"]


def test_single_child_match_routes_to_child(tmp_path: Path) -> None:
    tree = root_tree([route("team-a", {"service": "api"})])
    out = fire(tmp_path, envelope(tree, [alert("a1", {"alertname": "Y", "service": "api"})]))
    receivers = {r["receiver"] for r in out["routed"]}
    assert receivers == {"team-a"}


def test_child_inherits_parent_group_by(tmp_path: Path) -> None:
    tree = root_tree([route("team-a", {"service": "api"})], group_by=("alertname",))
    out = fire(tmp_path, envelope(tree, [alert("a1", {"alertname": "Y", "service": "api"})]))
    [g] = out["routed"]
    assert g["group_by"] == ["alertname"]


def test_continue_true_splits_alert_to_multiple_receivers(tmp_path: Path) -> None:
    tree = root_tree([
        route("team-a", {"service": "api"}, cont=True),
        route("team-b", {"service": "api"}),
    ])
    out = fire(tmp_path, envelope(tree, [alert("a1", {"alertname": "Y", "service": "api"})]))
    receivers = sorted({r["receiver"] for r in out["routed"]})
    assert receivers == ["team-a", "team-b"]


def test_continue_false_short_circuits_siblings(tmp_path: Path) -> None:
    tree = root_tree([
        route("team-a", {"service": "api"}, cont=False),
        route("team-b", {"service": "api"}),
    ])
    out = fire(tmp_path, envelope(tree, [alert("a1", {"alertname": "Y", "service": "api"})]))
    receivers = {r["receiver"] for r in out["routed"]}
    assert receivers == {"team-a"}


def test_nested_route_descent(tmp_path: Path) -> None:
    tree = root_tree([
        route("team-a", {"service": "api"}, routes=[
            route("team-a-prod", {"env": "prod"}),
        ]),
    ])
    out = fire(tmp_path, envelope(tree, [alert("a1", {"alertname": "Y", "service": "api", "env": "prod"})]))
    receivers = {r["receiver"] for r in out["routed"]}
    assert receivers == {"team-a-prod"}


def test_inhibit_suppresses_target_when_source_present(tmp_path: Path) -> None:
    alerts = [
        alert("s1", {"alertname": "Down", "severity": "critical", "service": "api"}),
        alert("t1", {"alertname": "Down", "severity": "warning", "service": "api"}),
    ]
    rules = [{
        "source_matchers": {"severity": "critical"},
        "target_matchers": {"severity": "warning"},
        "equal": ["alertname"],
    }]
    out = fire(tmp_path, envelope(root_tree(), alerts, rules))
    assert "t1" in out["inhibited"]
    routed_alert_ids = [a for g in out["routed"] for a in g["alerts"]]
    assert "t1" not in routed_alert_ids


def test_inhibit_does_not_fire_when_equal_labels_differ(tmp_path: Path) -> None:
    alerts = [
        alert("s1", {"alertname": "DownA", "severity": "critical"}),
        alert("t1", {"alertname": "DownB", "severity": "warning"}),
    ]
    rules = [{
        "source_matchers": {"severity": "critical"},
        "target_matchers": {"severity": "warning"},
        "equal": ["alertname"],
    }]
    out = fire(tmp_path, envelope(root_tree(), alerts, rules))
    assert "t1" not in out["inhibited"]


def test_source_alert_not_inhibited_by_itself(tmp_path: Path) -> None:
    alerts = [alert("s1", {"alertname": "X", "severity": "critical"})]
    rules = [{
        "source_matchers": {"severity": "critical"},
        "target_matchers": {"severity": "critical"},
        "equal": ["alertname"],
    }]
    out = fire(tmp_path, envelope(root_tree(), alerts, rules))
    assert out["inhibited"] == []


def test_routed_groups_sorted_by_receiver_then_group_key(tmp_path: Path) -> None:
    tree = root_tree([
        route("zeta", {"team": "z"}),
        route("alpha", {"team": "a"}),
    ], group_by=("team",))
    alerts = [
        alert("x1", {"alertname": "X", "team": "z"}),
        alert("x2", {"alertname": "X", "team": "a"}),
    ]
    out = fire(tmp_path, envelope(tree, alerts))
    receivers = [g["receiver"] for g in out["routed"]]
    assert receivers == ["alpha", "zeta"]


def test_missing_group_by_label_uses_missing_placeholder(tmp_path: Path) -> None:
    tree = root_tree(group_by=("alertname", "team"))
    out = fire(tmp_path, envelope(tree, [alert("x1", {"alertname": "X"})]))
    [g] = out["routed"]
    assert "team=<missing>" in g["group_key"]
    assert any(e["kind"] == "unknown_label_in_group_by" for e in out["errors"])
