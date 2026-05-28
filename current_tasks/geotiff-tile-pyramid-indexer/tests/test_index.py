from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

TASK_ROOT = Path(os.environ.get("TASK_ROOT", Path(__file__).resolve().parents[1]))


def run_cli(tmp_path: Path, payload: dict) -> dict:
    input_path = tmp_path / "input.json"
    output_path = tmp_path / "output.json"
    input_path.write_text(json.dumps(payload), encoding="utf-8")
    env = os.environ.copy()
    env["PYTHONPATH"] = str(TASK_ROOT)
    completed = subprocess.run(
        [sys.executable, "-m", "geopyramid.index", str(input_path), str(output_path)],
        cwd=TASK_ROOT,
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    return json.loads(output_path.read_text(encoding="utf-8"))


def raster(raster_id: str = "scene", transform: list[float] | None = None, width: int = 20, height: int = 20) -> dict:
    return {
        "id": raster_id,
        "crs": "EPSG:4326",
        "width": width,
        "height": height,
        "transform": transform or [-10.0, 1.0, 0.0, 10.0, 0.0, -1.0],
        "overviews": [1, 4, 16, 64],
    }


def base_payload() -> dict:
    return {"tile_size": 10, "zooms": [0, 1, 2], "rasters": [raster()]}


def test_regular_bbox_and_tile_coverage(tmp_path: Path) -> None:
    out = run_cli(tmp_path, base_payload())
    assert out["ok"] is True
    assert out["rasters"][0]["bbox"] == [-10.0, -10.0, 10.0, 10.0]
    z1_tiles = {(tile["x"], tile["y"]) for tile in out["tiles"] if tile["z"] == 1}
    assert z1_tiles == {(0, 0), (0, 1), (1, 0), (1, 1)}


def test_half_open_edges_do_not_include_far_side_tile(tmp_path: Path) -> None:
    payload = {"tile_size": 2, "zooms": [1], "rasters": [raster(transform=[-180.0, 90.0, 0.0, 90.0, 0.0, -90.0], width=2, height=1)]}
    out = run_cli(tmp_path, payload)
    assert [(tile["x"], tile["y"]) for tile in out["tiles"]] == [(0, 0)]
    assert out["tiles"][0]["bounds"] == [-180.0, 0.0, 0.0, 90.0]


def test_overview_selection_uses_largest_factor_not_coarser_than_tile(tmp_path: Path) -> None:
    out = run_cli(tmp_path, base_payload())
    overview_by_zoom = {}
    for tile in out["tiles"]:
        overview_by_zoom.setdefault(tile["z"], tile["rasters"][0]["overview"])
    assert overview_by_zoom[0] == 16
    assert overview_by_zoom[2] == 4


def test_antimeridian_crossing_is_split_into_normalized_segments(tmp_path: Path) -> None:
    payload = {"tile_size": 10, "zooms": [2], "rasters": [raster(transform=[170.0, 1.0, 0.0, 5.0, 0.0, -1.0], width=20, height=10)]}
    out = run_cli(tmp_path, payload)
    assert out["rasters"][0]["bbox"] == [170.0, -5.0, -170.0, 5.0]
    assert out["rasters"][0]["segments"] == [[-180.0, -5.0, -170.0, 5.0], [170.0, -5.0, 180.0, 5.0]]
    assert {(tile["x"], tile["y"]) for tile in out["tiles"]} == {(0, 1), (0, 2), (3, 1), (3, 2)}


def test_native_zoom_is_highest_requested_without_oversampling(tmp_path: Path) -> None:
    payload = {"tile_size": 10, "zooms": [0, 1, 2, 3, 4, 5], "rasters": [raster()]}
    out = run_cli(tmp_path, payload)
    assert out["rasters"][0]["native_zoom"] == 5


def test_tiles_and_tile_rasters_are_sorted_deterministically(tmp_path: Path) -> None:
    payload = {"tile_size": 10, "zooms": [1, 0], "rasters": [raster("b"), raster("a")]}
    out = run_cli(tmp_path, payload)
    assert [(tile["z"], tile["x"], tile["y"]) for tile in out["tiles"]] == sorted((tile["z"], tile["x"], tile["y"]) for tile in out["tiles"])
    assert out["tiles"][0]["rasters"] == [{"id": "a", "overview": 16}, {"id": "b", "overview": 16}]


def test_duplicate_raster_ids_are_errors(tmp_path: Path) -> None:
    payload = {"tile_size": 10, "zooms": [0], "rasters": [raster("dup"), raster("dup")]}
    out = run_cli(tmp_path, payload)
    assert out["ok"] is False
    assert out["errors"][0]["code"] == "duplicate_raster"


def test_unsupported_crs_is_error(tmp_path: Path) -> None:
    payload = base_payload()
    payload["rasters"][0]["crs"] = "EPSG:3857"
    out = run_cli(tmp_path, payload)
    assert out["ok"] is False
    assert out["errors"][0]["code"] == "unsupported_crs"


def test_rotated_transform_is_error(tmp_path: Path) -> None:
    payload = base_payload()
    payload["rasters"][0]["transform"][2] = 0.1
    out = run_cli(tmp_path, payload)
    assert out["ok"] is False
    assert out["errors"][0]["code"] == "rotated_transform"


def test_bad_dimensions_are_error(tmp_path: Path) -> None:
    payload = base_payload()
    payload["rasters"][0]["height"] = 0
    out = run_cli(tmp_path, payload)
    assert out["ok"] is False
    assert out["errors"][0]["code"] == "bad_dimensions"
