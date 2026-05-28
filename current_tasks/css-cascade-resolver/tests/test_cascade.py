# harbor-task css-cascade-resolver
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(os.environ.get("TASK_ROOT", Path(__file__).resolve().parents[1]))


def invoke(tmp_path: Path, payload: dict) -> dict:
    src = tmp_path / "doc.json"
    dst = tmp_path / "out.json"
    src.write_text(json.dumps(payload), encoding="utf-8")
    sys.path.insert(0, str(ROOT))
    try:
        from csscascade import resolve
        code = resolve.main([str(src), str(dst)])
    finally:
        try:
            sys.path.remove(str(ROOT))
        except ValueError:
            pass
    assert code == 0, f"exit {code}"
    return json.loads(dst.read_text(encoding="utf-8"))


def sel(tag="*", classes=None, id_=None, where=False):
    return {"tag": tag, "classes": list(classes or []), "id": id_, "where": where}


def decl(prop, val, important=False):
    return {"property": prop, "value": val, "important": important}


def rule(rid, layer, selector, decls, source_order):
    return {
        "id": rid,
        "layer": layer,
        "selector": selector,
        "declarations": list(decls),
        "source_order": source_order,
    }


def el(eid, tag, classes=None, element_id=None):
    return {"id": eid, "tag": tag, "classes": list(classes or []), "element_id": element_id}


def doc(rules, elements, query, layers=None):
    return {
        "layers": layers if layers is not None else ["base", "components", "utilities"],
        "rules": list(rules),
        "elements": list(elements),
        "query": list(query),
    }


def test_output_top_level_keys_are_exact(tmp_path: Path) -> None:
    out = invoke(tmp_path, doc([], [el("e1", "div")], ["color"]))
    assert set(out) == {"resolved", "unresolved", "errors", "valid"}


def test_single_rule_resolves_with_value_and_layer(tmp_path: Path) -> None:
    rules = [rule("r1", "components", sel("button", ["primary"]), [decl("color", "blue")], 10)]
    elements = [el("e1", "button", ["primary"])]
    out = invoke(tmp_path, doc(rules, elements, ["color"]))
    assert out["valid"] is True
    [entry] = out["resolved"]
    assert entry["winner_rule"] == "r1"
    assert entry["value"] == "blue"
    assert entry["layer"] == "components"
    assert entry["specificity"] == [0, 1, 1]


def test_specificity_more_classes_wins_over_fewer(tmp_path: Path) -> None:
    rules = [
        rule("low", "base", sel("button", ["a"]), [decl("color", "red")], 5),
        rule("high", "base", sel("button", ["a", "b"]), [decl("color", "blue")], 4),
    ]
    out = invoke(tmp_path, doc(rules, [el("e1", "button", ["a", "b"])], ["color"]))
    [entry] = out["resolved"]
    assert entry["winner_rule"] == "high"
    assert entry["value"] == "blue"


def test_source_order_breaks_full_specificity_tie(tmp_path: Path) -> None:
    rules = [
        rule("first", "base", sel("button", ["x"]), [decl("color", "red")], 3),
        rule("later", "base", sel("button", ["x"]), [decl("color", "green")], 50),
    ]
    out = invoke(tmp_path, doc(rules, [el("e1", "button", ["x"])], ["color"]))
    [entry] = out["resolved"]
    assert entry["winner_rule"] == "later"
    assert entry["value"] == "green"


def test_normal_decl_later_layer_beats_earlier(tmp_path: Path) -> None:
    rules = [
        rule("base_r", "base", sel("div"), [decl("color", "red")], 1),
        rule("util_r", "utilities", sel("div"), [decl("color", "yellow")], 2),
    ]
    out = invoke(tmp_path, doc(rules, [el("e1", "div")], ["color"]))
    [entry] = out["resolved"]
    assert entry["winner_rule"] == "util_r"


def test_important_reverses_layer_ordering(tmp_path: Path) -> None:
    rules = [
        rule("base_r", "base", sel("div"), [decl("color", "red", important=True)], 1),
        rule("util_r", "utilities", sel("div"), [decl("color", "yellow", important=True)], 2),
    ]
    out = invoke(tmp_path, doc(rules, [el("e1", "div")], ["color"]))
    [entry] = out["resolved"]
    assert entry["winner_rule"] == "base_r"
    assert entry["important"] is True


def test_unlayered_important_beats_layered_important(tmp_path: Path) -> None:
    rules = [
        rule("base_r", "base", sel("div"), [decl("color", "red", important=True)], 1),
        rule("free_r", None, sel("div"), [decl("color", "purple", important=True)], 2),
    ]
    out = invoke(tmp_path, doc(rules, [el("e1", "div")], ["color"]))
    [entry] = out["resolved"]
    assert entry["winner_rule"] == "free_r"


def test_layered_normal_beats_unlayered_normal(tmp_path: Path) -> None:
    rules = [
        rule("free_r", None, sel("div", ["a", "b", "c"]), [decl("color", "purple")], 50),
        rule("base_r", "base", sel("div"), [decl("color", "red")], 1),
    ]
    out = invoke(tmp_path, doc(rules, [el("e1", "div", ["a", "b", "c"])], ["color"]))
    [entry] = out["resolved"]
    assert entry["winner_rule"] == "base_r"


def test_where_zeros_specificity(tmp_path: Path) -> None:
    rules = [
        rule("w", "base", sel("div", ["a", "b", "c"], where=True), [decl("color", "red")], 1),
        rule("plain", "base", sel("div", ["a"]), [decl("color", "green")], 2),
    ]
    out = invoke(tmp_path, doc(rules, [el("e1", "div", ["a", "b", "c"])], ["color"]))
    [entry] = out["resolved"]
    assert entry["winner_rule"] == "plain"


def test_unmatched_property_is_unresolved_not_error(tmp_path: Path) -> None:
    rules = [rule("r1", "base", sel("button"), [decl("color", "red")], 1)]
    out = invoke(tmp_path, doc(rules, [el("e1", "div")], ["color"]))
    assert out["resolved"] == []
    assert out["unresolved"] == [{"element": "e1", "property": "color", "reason": "no_match"}]
    assert out["errors"] == []
    assert out["valid"] is True


def test_unknown_layer_in_rule_emits_error_and_excludes_rule(tmp_path: Path) -> None:
    rules = [
        rule("ghost", "phantom", sel("div"), [decl("color", "red")], 1),
        rule("ok", "base", sel("div"), [decl("color", "green")], 2),
    ]
    out = invoke(tmp_path, doc(rules, [el("e1", "div")], ["color"]))
    assert out["valid"] is False
    assert any(e["kind"] == "unknown_layer_in_rule" for e in out["errors"])
    [entry] = out["resolved"]
    assert entry["winner_rule"] == "ok"


def test_emit_order_is_elements_outer_query_inner(tmp_path: Path) -> None:
    rules = [
        rule("c", "base", sel("*"), [decl("color", "red")], 1),
        rule("b", "base", sel("*"), [decl("background", "white")], 2),
    ]
    elements = [el("e1", "div"), el("e2", "span")]
    out = invoke(tmp_path, doc(rules, elements, ["color", "background"]))
    pairs = [(r["element"], r["property"]) for r in out["resolved"]]
    assert pairs == [("e1", "color"), ("e1", "background"), ("e2", "color"), ("e2", "background")]


def test_id_selector_outranks_many_classes(tmp_path: Path) -> None:
    rules = [
        rule("by_id", "base", sel("div", id_="hero"), [decl("color", "red")], 1),
        rule("by_classes", "base", sel("div", ["a", "b", "c", "d", "e"]), [decl("color", "green")], 2),
    ]
    elements = [el("e1", "div", ["a", "b", "c", "d", "e"], element_id="hero")]
    out = invoke(tmp_path, doc(rules, elements, ["color"]))
    [entry] = out["resolved"]
    assert entry["winner_rule"] == "by_id"
    assert entry["specificity"] == [1, 0, 1]
