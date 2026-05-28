#!/usr/bin/env bash
# harbor-task geotiff-tile-pyramid-indexer
set -euo pipefail

script_dir="$(cd "$(dirname "$0")" && pwd)"
target=""
for candidate in "${TASK_ROOT:-}" "$PWD" "$script_dir/.." "/workspace" "/app" "/task"; do
  if [ -n "$candidate" ] && [ -f "$candidate/geopyramid/index.py" ]; then
    target="$candidate/geopyramid/index.py"
    break
  fi
done

if [ -z "$target" ]; then
  echo "could not locate geopyramid/index.py" >&2
  exit 1
fi

cat > "$target" <<'PY'
from __future__ import annotations

import json
import math
import sys
from typing import Any

EPS = 1e-12


def round6(value: float) -> float:
    value = round(float(value), 6)
    return 0.0 if value == -0.0 else value


def fail(code: str, message: str) -> dict[str, Any]:
    return {"ok": False, "errors": [{"code": code, "message": message}], "rasters": [], "tiles": []}


def is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def grid_pixel(tile_size: int, z: int) -> float:
    return max(360.0 / (tile_size * (2**z)), 180.0 / (tile_size * (2**z)))


def tile_bounds(z: int, x: int, y: int) -> list[float]:
    n = 2**z
    west = -180.0 + x * 360.0 / n
    east = -180.0 + (x + 1) * 360.0 / n
    north = 90.0 - y * 180.0 / n
    south = 90.0 - (y + 1) * 180.0 / n
    return [round6(west), round6(south), round6(east), round6(north)]


def normalize_segments(west: float, east: float, south: float, north: float) -> list[list[float]]:
    segments: list[list[float]] = []
    for shift in range(-4, 5):
        world_west = -180.0 + 360.0 * shift
        world_east = 180.0 + 360.0 * shift
        a = max(west, world_west)
        b = min(east, world_east)
        if b - a > EPS:
            segments.append([a - 360.0 * shift, south, b - 360.0 * shift, north])
    segments.sort(key=lambda row: row[0])
    return segments


def tile_range_for_segment(segment: list[float], z: int) -> tuple[range, range]:
    west, south, east, north = segment
    n = 2**z
    min_x = math.floor(((west + 180.0) / 360.0) * n)
    max_x = math.floor((((east + 180.0) / 360.0) * n) - EPS)
    min_y = math.floor(((90.0 - north) / 180.0) * n)
    max_y = math.floor((((90.0 - south) / 180.0) * n) - EPS)
    min_x = max(0, min(n - 1, min_x))
    max_x = max(0, min(n - 1, max_x))
    min_y = max(0, min(n - 1, min_y))
    max_y = max(0, min(n - 1, max_y))
    return range(min_x, max_x + 1), range(min_y, max_y + 1)


def solve(data: Any) -> dict[str, Any]:
    if not isinstance(data, dict):
        return fail("bad_schema", "input must be a JSON object")
    tile_size = data.get("tile_size")
    zooms = data.get("zooms")
    rasters_raw = data.get("rasters")
    if not isinstance(tile_size, int) or isinstance(tile_size, bool) or tile_size <= 0:
        return fail("bad_schema", "tile_size must be a positive integer")
    if not isinstance(zooms, list) or not zooms or not all(isinstance(z, int) and not isinstance(z, bool) and z >= 0 for z in zooms):
        return fail("bad_zoom", "zooms must be non-negative integers")
    zooms_sorted = sorted(set(zooms))
    if not isinstance(rasters_raw, list):
        return fail("bad_schema", "rasters must be a list")

    seen: set[str] = set()
    raster_records: list[dict[str, Any]] = []
    tile_map: dict[tuple[int, int, int], dict[str, Any]] = {}

    for raster in rasters_raw:
        if not isinstance(raster, dict) or not isinstance(raster.get("id"), str):
            return fail("bad_schema", "each raster needs a string id")
        rid = raster["id"]
        if rid in seen:
            return fail("duplicate_raster", f"duplicate raster id {rid}")
        seen.add(rid)
        if raster.get("crs") != "EPSG:4326":
            return fail("unsupported_crs", f"unsupported CRS for {rid}")
        width = raster.get("width")
        height = raster.get("height")
        if not isinstance(width, int) or isinstance(width, bool) or not isinstance(height, int) or isinstance(height, bool) or width <= 0 or height <= 0:
            return fail("bad_dimensions", f"bad dimensions for {rid}")
        transform = raster.get("transform")
        if not isinstance(transform, list) or len(transform) != 6 or not all(is_number(v) for v in transform):
            return fail("bad_schema", f"bad transform for {rid}")
        ox, px, rx, oy, ry, py = [float(v) for v in transform]
        if abs(rx) > EPS or abs(ry) > EPS or px <= 0 or py >= 0:
            return fail("rotated_transform", f"only north-up transforms are supported for {rid}")
        overviews_raw = raster.get("overviews", [1])
        if not isinstance(overviews_raw, list) or not overviews_raw or not all(isinstance(v, int) and not isinstance(v, bool) and v > 0 for v in overviews_raw):
            return fail("bad_schema", f"overviews for {rid} must be positive integers")
        overviews = sorted(set(overviews_raw))

        xs = [ox, ox + px * width]
        ys = [oy, oy + py * height]
        west_raw = min(xs)
        east_raw = max(xs)
        south = max(-90.0, min(ys))
        north = min(90.0, max(ys))
        if east_raw - west_raw <= EPS or north - south <= EPS:
            return fail("empty_coverage", f"empty coverage for {rid}")
        segments = normalize_segments(west_raw, east_raw, south, north)
        if not segments:
            return fail("empty_coverage", f"no normalized coverage for {rid}")
        if west_raw < -180.0 or east_raw > 180.0:
            bbox = [segments[-1][0], south, segments[0][2], north]
        else:
            bbox = [west_raw, south, east_raw, north]
        source_resolution = max(abs(px), abs(py))
        native_candidates = [z for z in zooms_sorted if grid_pixel(tile_size, z) + EPS >= source_resolution]
        native_zoom = max(native_candidates) if native_candidates else min(zooms_sorted)

        raster_records.append(
            {
                "id": rid,
                "bbox": [round6(v) for v in bbox],
                "segments": [[round6(v) for v in segment] for segment in segments],
                "pixel_size": [round6(abs(px)), round6(abs(py))],
                "native_zoom": native_zoom,
            }
        )

        for z in zooms_sorted:
            degree_per_pixel = grid_pixel(tile_size, z)
            eligible = [factor for factor in overviews if source_resolution * factor <= degree_per_pixel + EPS]
            overview = max(eligible) if eligible else min(overviews)
            for segment in segments:
                xr, yr = tile_range_for_segment(segment, z)
                for x in xr:
                    for y in yr:
                        key = (z, x, y)
                        tile = tile_map.setdefault(key, {"z": z, "x": x, "y": y, "bounds": tile_bounds(z, x, y), "rasters": []})
                        tile["rasters"].append({"id": rid, "overview": overview})

    for tile in tile_map.values():
        tile["rasters"].sort(key=lambda item: item["id"])
    raster_records.sort(key=lambda item: item["id"])
    tiles = [tile_map[key] for key in sorted(tile_map)]
    return {"ok": True, "errors": [], "rasters": raster_records, "tiles": tiles}


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv if argv is None else argv)
    if len(args) != 3:
        print("usage: python -m geopyramid.index INPUT.json OUTPUT.json", file=sys.stderr)
        return 2
    try:
        with open(args[1], "r", encoding="utf-8") as handle:
            data = json.load(handle)
        result = solve(data)
    except Exception as exc:
        result = fail("bad_schema", str(exc))
    with open(args[2], "w", encoding="utf-8") as handle:
        json.dump(result, handle, sort_keys=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
PY
