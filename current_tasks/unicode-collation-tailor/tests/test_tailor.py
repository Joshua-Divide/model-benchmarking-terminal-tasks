from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(os.environ.get("TASK_ROOT", Path(__file__).resolve().parents[1]))


def run_tailor(tmp_path: Path, payload: dict) -> dict:
    src = tmp_path / "in.json"
    dst = tmp_path / "out.json"
    src.write_text(json.dumps(payload), encoding="utf-8")
    sys.path.insert(0, str(ROOT))
    try:
        from ucollate import tailor
        rc = tailor.main([str(src), str(dst)])
    finally:
        try:
            sys.path.remove(str(ROOT))
        except ValueError:
            pass
    assert rc == 0
    return json.loads(dst.read_text(encoding="utf-8"))


def payload(items, rules=None, comparisons=None):
    return {"rules": rules or {}, "items": items, "comparisons": comparisons or []}


def test_output_shape_for_empty_payload(tmp_path: Path) -> None:
    out = run_tailor(tmp_path, payload([]))
    assert set(out) == {"sorted", "keys", "comparisons", "errors", "valid"}


def test_base_order_sorts_known_letters(tmp_path: Path) -> None:
    rules = {"base_order": ["a", "b", "c"]}
    out = run_tailor(tmp_path, payload(["c", "a", "b"], rules))
    assert out["sorted"] == ["a", "b", "c"]


def test_spanish_ch_contraction_sorts_after_c_before_d(tmp_path: Path) -> None:
    rules = {"base_order": ["c", "ch", "d"], "contractions": {"ch": "ch"}}
    out = run_tailor(tmp_path, payload(["dado", "chico", "casa"], rules))
    assert out["sorted"] == ["casa", "chico", "dado"]


def test_longest_contraction_wins(tmp_path: Path) -> None:
    rules = {"base_order": ["c", "h", "ch", "cch"], "contractions": {"ch": "ch", "cch": "cch"}}
    out = run_tailor(tmp_path, payload(["ccha", "cha"], rules))
    assert out["keys"]["ccha"]["primary"][0] == 4
    assert out["sorted"] == ["cha", "ccha"]


def test_expansion_treats_ae_ligature_as_a_e(tmp_path: Path) -> None:
    rules = {"base_order": ["a", "e", "f", "n"], "expansions": {"æ": ["a", "e"]}}
    out = run_tailor(tmp_path, payload(["af", "æn"], rules))
    assert out["sorted"] == ["æn", "af"]
    assert out["keys"]["æn"]["primary"][:2] == [1, 2]


def test_ignored_punctuation_does_not_change_primary_key(tmp_path: Path) -> None:
    rules = {"base_order": ["a", "b"], "ignore": ["-", " "]}
    out = run_tailor(tmp_path, payload(["a-b", "ab"], rules))
    assert out["keys"]["a-b"]["primary"] == out["keys"]["ab"]["primary"]
    assert out["comparisons"] == []


def test_canonical_accent_sorts_after_plain_base(tmp_path: Path) -> None:
    rules = {"base_order": ["e"]}
    out = run_tailor(tmp_path, payload(["é", "e"], rules))
    assert out["sorted"] == ["e", "é"]
    assert out["keys"]["é"]["secondary"]


def test_lower_case_first_mode(tmp_path: Path) -> None:
    rules = {"base_order": ["a"], "case_first": "lower"}
    out = run_tailor(tmp_path, payload(["A", "a"], rules))
    assert out["sorted"] == ["a", "A"]


def test_upper_case_first_mode(tmp_path: Path) -> None:
    rules = {"base_order": ["a"], "case_first": "upper"}
    out = run_tailor(tmp_path, payload(["a", "A"], rules))
    assert out["sorted"] == ["A", "a"]


def test_unknown_characters_sort_after_known_by_codepoint(tmp_path: Path) -> None:
    rules = {"base_order": ["a"]}
    out = run_tailor(tmp_path, payload(["z", "a", "x"], rules))
    assert out["sorted"] == ["a", "x", "z"]


def test_comparison_signs_are_reported(tmp_path: Path) -> None:
    rules = {"base_order": ["a", "b", "c"]}
    comparisons = [{"id": "lt", "left": "a", "right": "b"}, {"id": "gt", "left": "c", "right": "b"}]
    out = run_tailor(tmp_path, payload([], rules, comparisons))
    assert out["comparisons"] == [{"id": "lt", "sign": -1}, {"id": "gt", "sign": 1}]


def test_invalid_records_emit_errors(tmp_path: Path) -> None:
    out = run_tailor(tmp_path, payload(["a", 3], {}, [{"id": "bad", "left": "a"}]))
    assert not out["valid"]
    assert {e["kind"] for e in out["errors"]} == {"invalid_item", "invalid_comparison"}
