# harbor-task epub-spine-anchor-rewriter
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(os.environ.get("TASK_ROOT", Path(__file__).resolve().parents[1]))


def run_rewrite(tmp_path: Path, payload: dict) -> dict:
    inp = tmp_path / "in.json"
    out = tmp_path / "out.json"
    inp.write_text(json.dumps(payload), encoding="utf-8")
    proc = subprocess.run([sys.executable, "-m", "epubanchor.rewrite", str(inp), str(out)], cwd=ROOT, env={**os.environ, "PYTHONPATH": str(ROOT)}, text=True, capture_output=True, check=False)
    assert proc.returncode == 0, proc.stderr
    return json.loads(out.read_text(encoding="utf-8"))


def book(links: list[dict], docs: list[dict] | None = None, spine: list[str] | None = None) -> dict:
    docs = docs or [
        {"href": "Text/ch01.xhtml", "anchors": {"old": "new", "same": "same", "space id": "space-new"}},
        {"href": "Text/ch02.xhtml", "anchors": {"top": "top2"}},
        {"href": "Notes/end.xhtml", "anchors": {"n1": "note-1"}},
    ]
    return {"documents": docs, "spine": spine or ["Text/ch01.xhtml", "Text/ch02.xhtml"], "links": links}


def test_same_document_fragment_is_rewritten(tmp_path: Path) -> None:
    out = run_rewrite(tmp_path, book([{"id": "a", "from": "Text/ch01.xhtml", "href": "#old"}]))
    link = out["links"][0]
    assert link["status"] == "rewritten"
    assert link["target_href"] == "Text/ch01.xhtml#new"
    assert link["target_spine_index"] == 0


def test_relative_parent_path_is_normalized(tmp_path: Path) -> None:
    out = run_rewrite(tmp_path, book([{"id": "b", "from": "Text/ch02.xhtml", "href": "../Notes/end.xhtml#n1"}], spine=["Text/ch01.xhtml", "Text/ch02.xhtml", "Notes/end.xhtml"]))
    assert out["links"][0]["target_document"] == "Notes/end.xhtml"
    assert out["links"][0]["target_href"] == "Notes/end.xhtml#note-1"
    assert out["links"][0]["target_spine_index"] == 2


def test_fragmentless_spine_link_status(tmp_path: Path) -> None:
    out = run_rewrite(tmp_path, book([{"id": "c", "from": "Text/ch01.xhtml", "href": "ch02.xhtml"}]))
    assert out["links"][0]["status"] == "spine"
    assert out["links"][0]["fragment"] is None


def test_missing_document_status(tmp_path: Path) -> None:
    out = run_rewrite(tmp_path, book([{"id": "d", "from": "Text/ch01.xhtml", "href": "missing.xhtml#a"}]))
    assert out["links"][0]["status"] == "missing_document"
    assert out["links"][0]["target_spine_index"] is None


def test_unspined_document_status(tmp_path: Path) -> None:
    out = run_rewrite(tmp_path, book([{"id": "e", "from": "Text/ch01.xhtml", "href": "../Notes/end.xhtml#n1"}]))
    assert out["links"][0]["status"] == "unspined_document"
    assert out["links"][0]["target_document"] == "Notes/end.xhtml"


def test_missing_anchor_status_keeps_decoded_fragment(tmp_path: Path) -> None:
    out = run_rewrite(tmp_path, book([{"id": "f", "from": "Text/ch01.xhtml", "href": "ch02.xhtml#missing%20id"}]))
    link = out["links"][0]
    assert link["status"] == "missing_anchor"
    assert link["fragment"] == "missing id"
    assert link["target_href"] == "Text/ch02.xhtml#missing id"


def test_percent_decoded_fragment_is_mapped(tmp_path: Path) -> None:
    out = run_rewrite(tmp_path, book([{"id": "g", "from": "Text/ch01.xhtml", "href": "#space%20id"}]))
    assert out["links"][0]["target_href"] == "Text/ch01.xhtml#space-new"


def test_query_string_is_preserved_before_fragment(tmp_path: Path) -> None:
    out = run_rewrite(tmp_path, book([{"id": "h", "from": "Text/ch01.xhtml", "href": "ch02.xhtml?view=print#top"}]))
    assert out["links"][0]["target_href"] == "Text/ch02.xhtml?view=print#top2"


def test_link_order_and_summary_counts_are_preserved(tmp_path: Path) -> None:
    links = [
        {"id": "one", "from": "Text/ch01.xhtml", "href": "#old"},
        {"id": "two", "from": "Text/ch01.xhtml", "href": "missing.xhtml#a"},
        {"id": "three", "from": "Text/ch01.xhtml", "href": "ch02.xhtml"},
    ]
    out = run_rewrite(tmp_path, book(links))
    assert [l["id"] for l in out["links"]] == ["one", "two", "three"]
    assert out["summary"]["link_count"] == 3
    assert out["summary"]["rewritten"] == 1
    assert out["summary"]["spine"] == 1


def test_dot_segments_do_not_escape_below_package_root(tmp_path: Path) -> None:
    out = run_rewrite(tmp_path, book([{"id": "i", "from": "Text/ch01.xhtml", "href": "../../Text/ch02.xhtml#top"}]))
    assert out["links"][0]["target_document"] == "Text/ch02.xhtml"
    assert out["links"][0]["status"] == "rewritten"


def test_duplicate_manifest_document_exits_two_without_output(tmp_path: Path) -> None:
    docs = [{"href": "a.xhtml", "anchors": {}}, {"href": "a.xhtml", "anchors": {}}]
    inp = tmp_path / "in.json"
    out = tmp_path / "out.json"
    inp.write_text(json.dumps(book([], docs=docs, spine=["a.xhtml"])), encoding="utf-8")
    proc = subprocess.run([sys.executable, "-m", "epubanchor.rewrite", str(inp), str(out)], cwd=ROOT, env={**os.environ, "PYTHONPATH": str(ROOT)}, check=False)
    assert proc.returncode == 2
    assert not out.exists()
