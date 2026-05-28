# GeoTIFF Tile Pyramid Indexer

The GeoTIFF tile index CLI in `/workspace/geopyramid/index.py` is a placeholder. Fix it so it reads GeoTIFF-style metadata from JSON, computes geographic pyramid tile coverage, selects source overviews, and writes a deterministic tile index.

Run shape, using the system-wide Python installed in the image:

```bash
python -m geopyramid.index /workspace/input.json /workspace/output.json
```

The input file is a JSON object with this schema:

```json
{
  "tile_size": 256,
  "zooms": [0, 1, 2],
  "rasters": [
    {
      "id": "scene-a",
      "crs": "EPSG:4326",
      "width": 1024,
      "height": 512,
      "transform": [origin_x, pixel_width, row_rotation, origin_y, column_rotation, pixel_height],
      "overviews": [1, 2, 4, 8]
    }
  ]
}
```

`overviews` is optional and defaults to `[1]`. Only north-up `EPSG:4326` rasters are supported: `row_rotation` and `column_rotation` must be `0`, `pixel_width` must be positive, and `pixel_height` must be negative. The affine transform is the GDAL/GeoTIFF corner transform, so the four raster corner coordinates are at pixel coordinates `(0,0)`, `(width,0)`, `(0,height)`, and `(width,height)`.

The geographic tile pyramid is not Web Mercator. At zoom `z`, there are `2^z` columns and `2^z` rows over longitude `[-180, 180]` and latitude `[-90, 90]`. `x=0` is the westernmost column and `y=0` is the northernmost row. Tile bounds are `[west, south, east, north]`.

Coverage rules:

- Clamp latitude coverage to `[-90, 90]`.
- Split rasters crossing longitude `180` or `-180` into normalized antimeridian segments.
- A tile is included only when the raster segment and tile overlap with positive area. Edges are half-open, so a raster ending exactly on a tile boundary does not include the tile on the far side.
- Output tiles are sorted by `z`, then `x`, then `y`.
- Within each tile, `rasters` is sorted by raster id and each entry is `{"id": "...", "overview": factor}`.

For a tile at zoom `z`, the pyramid degree-per-pixel is `max(360 / (tile_size * 2^z), 180 / (tile_size * 2^z))`. Let source resolution be `max(abs(pixel_width), abs(pixel_height))`. Choose the largest overview factor whose `source_resolution * factor` is less than or equal to the tile degree-per-pixel. If no overview factor satisfies that rule, choose the smallest factor.

For each raster, `native_zoom` is the largest requested zoom whose degree-per-pixel is greater than or equal to the source resolution. If none satisfies the rule, use the smallest requested zoom.

The success output JSON must be:

```json
{
  "ok": true,
  "errors": [],
  "rasters": [
    {
      "id": "scene-a",
      "bbox": [west, south, east, north],
      "segments": [[west, south, east, north]],
      "pixel_size": [pixel_width_abs, pixel_height_abs],
      "native_zoom": 2
    }
  ],
  "tiles": [
    {
      "z": 1,
      "x": 0,
      "y": 0,
      "bounds": [-180.0, 0.0, 0.0, 90.0],
      "rasters": [{"id": "scene-a", "overview": 4}]
    }
  ]
}
```

All output numbers must be rounded to six decimal places. For antimeridian rasters, `bbox` uses `[west, south, east, north]` with `west > east` to show wrapped coverage, and `segments` lists the normalized non-wrapping pieces.

On invalid input, still write JSON and exit normally with:

```json
{
  "ok": false,
  "errors": [{"code": "bad_schema", "message": "human-readable detail"}],
  "rasters": [],
  "tiles": []
}
```

Use these error codes where applicable: `bad_schema`, `duplicate_raster`, `bad_zoom`, `unsupported_crs`, `rotated_transform`, `bad_dimensions`, and `empty_coverage`. Do not parse binary TIFF data, use third-party runtime packages, or access the network.
