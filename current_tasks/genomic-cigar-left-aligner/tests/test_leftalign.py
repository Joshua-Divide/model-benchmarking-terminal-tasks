from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(os.environ.get("TASK_ROOT", Path(__file__).resolve().parents[1]))


def run_align(tmp_path: Path, payload: dict) -> dict:
    src = tmp_path / "in.json"
    dst = tmp_path / "out.json"
    src.write_text(json.dumps(payload), encoding="utf-8")
    sys.path.insert(0, str(ROOT))
    try:
        from cigalign import leftalign
        rc = leftalign.main([str(src), str(dst)])
    finally:
        try:
            sys.path.remove(str(ROOT))
        except ValueError:
            pass
    assert rc == 0
    return json.loads(dst.read_text(encoding="utf-8"))


def rec(id_, pos, cigar, read):
    return {"id": id_, "pos": pos, "cigar": cigar, "read": read}


def test_output_shape(tmp_path: Path) -> None:
    out = run_align(tmp_path, {"reference": "ACGT", "records": []})
    assert set(out) == {"records", "errors", "valid"}


def test_insertion_left_aligns_through_ac_repeat(tmp_path: Path) -> None:
    out = run_align(tmp_path, {"reference": "ACACACAC", "records": [rec("i", 2, "2M2I2M", "ACACAC")]})
    assert out["records"][0] == {"id": "i", "pos": 0, "op": "I", "ref": "", "alt": "AC", "cigar": "2I"}


def test_insertion_left_aligns_homopolymer_to_zero(tmp_path: Path) -> None:
    out = run_align(tmp_path, {"reference": "AAAAAA", "records": [rec("i", 3, "1M1I2M", "AAAA")]})
    assert out["records"][0]["pos"] == 0
    assert out["records"][0]["alt"] == "A"


def test_insertion_that_cannot_move_stays_put(tmp_path: Path) -> None:
    out = run_align(tmp_path, {"reference": "ACGTAC", "records": [rec("i", 1, "2M1I2M", "CGTTA")]})
    assert out["records"][0]["pos"] == 3
    assert out["records"][0]["alt"] == "T"


def test_deletion_left_aligns_through_tandem_repeat(tmp_path: Path) -> None:
    out = run_align(tmp_path, {"reference": "ATATATAT", "records": [rec("d", 2, "2M2D2M", "ATAT")]})
    assert out["records"][0] == {"id": "d", "pos": 0, "op": "D", "ref": "AT", "alt": "", "cigar": "2D"}


def test_deletion_left_aligns_homopolymer(tmp_path: Path) -> None:
    out = run_align(tmp_path, {"reference": "CAAAAAAG", "records": [rec("d", 2, "2M2D2M", "AAAG")]})
    assert out["records"][0]["pos"] == 1
    assert out["records"][0]["ref"] == "AA"


def test_record_order_is_preserved(tmp_path: Path) -> None:
    payload = {"reference": "AAAAACCCCC", "records": [rec("b", 4, "1M1I1M", "AAC"), rec("a", 5, "2M1D2M", "CCCC")]}
    out = run_align(tmp_path, payload)
    assert [r["id"] for r in out["records"]] == ["b", "a"]


def test_reference_mismatch_is_error(tmp_path: Path) -> None:
    out = run_align(tmp_path, {"reference": "ACGT", "records": [rec("bad", 0, "2M1I", "TTG")]})
    assert out["records"] == []
    assert out["errors"][0]["kind"] == "reference_mismatch"


def test_invalid_cigar_is_error(tmp_path: Path) -> None:
    out = run_align(tmp_path, {"reference": "ACGT", "records": [rec("bad", 0, "1M1S", "A")]})
    assert out["errors"][0]["kind"] == "invalid_cigar"


def test_multiple_indels_are_rejected(tmp_path: Path) -> None:
    out = run_align(tmp_path, {"reference": "ACGTAC", "records": [rec("bad", 0, "1M1I1M1D1M", "AGCT")]})
    assert out["errors"][0]["kind"] == "multiple_indels"


def test_no_indel_is_rejected(tmp_path: Path) -> None:
    out = run_align(tmp_path, {"reference": "ACGT", "records": [rec("bad", 0, "4M", "ACGT")]})
    assert out["errors"][0]["kind"] == "no_indel"


def test_out_of_bounds_is_error(tmp_path: Path) -> None:
    out = run_align(tmp_path, {"reference": "ACGT", "records": [rec("bad", 3, "4M1I", "TAAA")]})
    assert out["errors"][0]["kind"] == "out_of_bounds"
