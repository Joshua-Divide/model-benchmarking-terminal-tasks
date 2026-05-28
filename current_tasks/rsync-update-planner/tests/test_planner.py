# harbor-task rsync-update-planner
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(os.environ.get("TASK_ROOT", Path(__file__).resolve().parents[1]))


def run_planner(tmp_path: Path, payload: dict) -> dict:
    src = tmp_path / "rs.json"
    dst = tmp_path / "rs_out.json"
    src.write_text(json.dumps(payload), encoding="utf-8")
    sys.path.insert(0, str(ROOT))
    try:
        from rsyncplan import planner
        rc = planner.main([str(src), str(dst)])
    finally:
        try:
            sys.path.remove(str(ROOT))
        except ValueError:
            pass
    assert rc == 0
    return json.loads(dst.read_text(encoding="utf-8"))


def file(path, mtime=100, size=10, checksum="x"):
    return {"path": path, "mtime": mtime, "size": size, "checksum": checksum}


def assemble(source=None, dest=None, link_dest=None, **options):
    opts = {"checksum": False, "size_only": False, "delete": False, "inplace": False}
    opts.update(options)
    return {
        "source_tree": list(source or []),
        "dest_tree": list(dest or []),
        "link_dest_trees": list(link_dest or []),
        "options": opts,
    }


def test_output_shape(tmp_path: Path) -> None:
    out = run_planner(tmp_path, assemble())
    assert set(out) == {"operations", "stats", "errors", "valid"}
    assert set(out["stats"]) == {"transfer", "skip", "hardlink", "delete", "total_bytes_transferred"}


def test_fresh_file_becomes_transfer(tmp_path: Path) -> None:
    out = run_planner(tmp_path, assemble(source=[file("a.txt")]))
    [op] = out["operations"]
    assert op["op"] == "transfer"
    assert op["source"] == "primary"


def test_identical_quick_check_becomes_skip(tmp_path: Path) -> None:
    out = run_planner(tmp_path, assemble(
        source=[file("a.txt", mtime=100, size=50, checksum="X")],
        dest=[file("a.txt", mtime=100, size=50, checksum="Y")],  # different checksum but quick-check ignores
    ))
    [op] = out["operations"]
    assert op["op"] == "skip"


def test_different_size_becomes_transfer(tmp_path: Path) -> None:
    out = run_planner(tmp_path, assemble(
        source=[file("a.txt", mtime=100, size=50)],
        dest=[file("a.txt", mtime=100, size=70)],
    ))
    [op] = out["operations"]
    assert op["op"] == "transfer"


def test_checksum_mode_skips_when_checksum_matches(tmp_path: Path) -> None:
    out = run_planner(tmp_path, assemble(
        source=[file("a.txt", mtime=200, size=50, checksum="abc")],
        dest=[file("a.txt", mtime=100, size=50, checksum="abc")],
        checksum=True,
    ))
    [op] = out["operations"]
    assert op["op"] == "skip"


def test_size_only_skips_when_sizes_match_despite_mtime(tmp_path: Path) -> None:
    out = run_planner(tmp_path, assemble(
        source=[file("a.txt", mtime=200, size=50, checksum="aaa")],
        dest=[file("a.txt", mtime=100, size=50, checksum="bbb")],
        size_only=True,
    ))
    [op] = out["operations"]
    assert op["op"] == "skip"


def test_link_dest_provides_hardlink_when_match(tmp_path: Path) -> None:
    out = run_planner(tmp_path, assemble(
        source=[file("a.txt", mtime=100, size=10, checksum="X")],
        dest=[],
        link_dest=[[file("a.txt", mtime=100, size=10, checksum="X")]],
    ))
    [op] = out["operations"]
    assert op["op"] == "hardlink"
    assert op["source"] == "linkdest-0"


def test_link_dest_picks_earlier_index_when_multiple_match(tmp_path: Path) -> None:
    f = file("a.txt", mtime=100, size=10, checksum="X")
    out = run_planner(tmp_path, assemble(
        source=[f],
        link_dest=[[file("a.txt", mtime=200, size=20)], [f.copy()]],  # 0 doesn't match, 1 does
    ))
    [op] = out["operations"]
    assert op["source"] == "linkdest-1"


def test_delete_off_suppresses_delete_for_dest_only_path(tmp_path: Path) -> None:
    out = run_planner(tmp_path, assemble(dest=[file("orphan.txt")]))
    ops = [op["op"] for op in out["operations"]]
    assert "delete" not in ops


def test_delete_on_emits_delete_for_dest_only(tmp_path: Path) -> None:
    out = run_planner(tmp_path, assemble(dest=[file("orphan.txt")], delete=True))
    [op] = out["operations"]
    assert op["op"] == "delete"


def test_operations_sorted_by_path(tmp_path: Path) -> None:
    out = run_planner(tmp_path, assemble(source=[file("zeta.txt"), file("alpha.txt"), file("mu.txt")]))
    paths = [op["path"] for op in out["operations"]]
    assert paths == sorted(paths)


def test_total_bytes_only_counts_transfers(tmp_path: Path) -> None:
    out = run_planner(tmp_path, assemble(
        source=[file("a.txt", mtime=100, size=50, checksum="X"), file("b.txt", mtime=100, size=30)],
        dest=[file("a.txt", mtime=100, size=50, checksum="X")],
    ))
    # a.txt skipped, b.txt transfer (30 bytes)
    assert out["stats"]["total_bytes_transferred"] == 30
    assert out["stats"]["transfer"] == 1
    assert out["stats"]["skip"] == 1


def test_conflicting_options_short_circuits(tmp_path: Path) -> None:
    out = run_planner(tmp_path, assemble(source=[file("a.txt")], checksum=True, size_only=True))
    assert out["operations"] == []
    assert any(e["kind"] == "conflicting_options" for e in out["errors"])
    assert out["valid"] is False
