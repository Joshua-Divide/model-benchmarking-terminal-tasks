from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(os.environ.get("TASK_ROOT", Path(__file__).resolve().parents[1]))
START = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"


def run_audit(tmp_path: Path, positions: list[dict]) -> dict:
    src = tmp_path / "in.json"
    dst = tmp_path / "out.json"
    src.write_text(json.dumps({"positions": positions}), encoding="utf-8")
    sys.path.insert(0, str(ROOT))
    try:
        from fenaudit import audit
        rc = audit.main([str(src), str(dst)])
    finally:
        try:
            sys.path.remove(str(ROOT))
        except ValueError:
            pass
    assert rc == 0
    return json.loads(dst.read_text(encoding="utf-8"))


def pos(id_, fen):
    return {"id": id_, "fen": fen}


def first_errors(out):
    return out["audits"][0]["errors"]


def test_output_shape_and_start_position(tmp_path: Path) -> None:
    out = run_audit(tmp_path, [pos("start", START)])
    assert set(out) == {"audits", "errors", "valid"}
    audit = out["audits"][0]
    assert audit["valid"] is True
    assert audit["kings"] == {"white": "e1", "black": "e8"}


def test_bad_field_count(tmp_path: Path) -> None:
    out = run_audit(tmp_path, [pos("bad", "8/8/8/8/8/8/8/8 w -")])
    assert "field_count" in first_errors(out)


def test_bad_board_rank_width(tmp_path: Path) -> None:
    out = run_audit(tmp_path, [pos("bad", "9/8/8/8/8/8/8/8 w - - 0 1")])
    assert "bad_board" in first_errors(out)


def test_missing_black_king_reports_king_count(tmp_path: Path) -> None:
    out = run_audit(tmp_path, [pos("bad", "8/8/8/8/8/8/8/4K3 w - - 0 1")])
    assert "king_count" in first_errors(out)


def test_adjacent_kings_are_illegal(tmp_path: Path) -> None:
    out = run_audit(tmp_path, [pos("bad", "8/8/8/8/8/8/4k3/4K3 w - - 0 1")])
    assert "adjacent_kings" in first_errors(out)


def test_pawn_on_back_rank_is_illegal(tmp_path: Path) -> None:
    out = run_audit(tmp_path, [pos("bad", "4k3/8/8/8/8/8/8/P3K3 w - - 0 1")])
    assert "pawn_rank" in first_errors(out)


def test_castling_right_requires_rook_and_king(tmp_path: Path) -> None:
    out = run_audit(tmp_path, [pos("bad", "4k3/8/8/8/8/8/8/4K3 w K - 0 1")])
    assert "bad_castling" in first_errors(out)


def test_en_passant_rank_must_match_side_to_move(tmp_path: Path) -> None:
    out = run_audit(tmp_path, [pos("bad", "4k3/8/8/3pP3/8/8/8/4K3 w - e3 0 1")])
    assert "bad_en_passant" in first_errors(out)


def test_en_passant_requires_adjacent_capturing_pawn(tmp_path: Path) -> None:
    out = run_audit(tmp_path, [pos("bad", "4k3/8/8/4p3/8/8/8/4K3 w - e6 0 1")])
    assert "bad_en_passant" in first_errors(out)


def test_opponent_in_check_is_detected(tmp_path: Path) -> None:
    out = run_audit(tmp_path, [pos("bad", "4k3/8/8/8/8/8/4R3/4K3 w - - 0 1")])
    assert "opponent_in_check" in first_errors(out)


def test_material_overage_is_detected(tmp_path: Path) -> None:
    out = run_audit(tmp_path, [pos("bad", "4k3/8/8/8/8/8/QQQ5/4K3 w - - 0 1")])
    assert "material_count" in first_errors(out)


def test_invalid_record_is_top_level_error(tmp_path: Path) -> None:
    out = run_audit(tmp_path, [{"id": "x"}])
    assert out["audits"] == []
    assert out["errors"][0]["kind"] == "invalid_record"


def test_audit_order_is_preserved(tmp_path: Path) -> None:
    out = run_audit(tmp_path, [pos("b", START), pos("a", START.replace(" w ", " b "))])
    assert [a["id"] for a in out["audits"]] == ["b", "a"]
