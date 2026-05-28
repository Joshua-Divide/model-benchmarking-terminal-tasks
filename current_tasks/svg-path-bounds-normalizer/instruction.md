<!-- harbor-task svg-path-bounds-normalizer -->
## Task

The SVG path utility at `/workspace/svgpathnorm/bounds.py` is a placeholder. Replace it with a real bounds calculator and normalizer for a practical SVG path subset.

The CLI must remain:

```bash
python -m svgpathnorm.bounds INPUT.json OUTPUT.json
```

The validator runs the command with the system-wide Python interpreter. Use only the standard library. Keep the implementation inside `/workspace/svgpathnorm/bounds.py`.

## Input JSON

```json
{
  "path": "M0,0 L10,0 L10,5 Z",
  "viewport": {"width": 100, "height": 80},
  "padding": 10,
  "precision": 3
}
```

`viewport`, `padding`, and `precision` are optional. Defaults are width `1`, height `1`, padding `0`, and precision `3`.

Supported path commands are `M`, `L`, `H`, `V`, `C`, `Q`, and `Z`, plus their lowercase relative forms. Repeated coordinate groups after `M`, `L`, `H`, `V`, `C`, or `Q` must be accepted using normal SVG semantics. Separators may be spaces, commas, or sign changes such as `M0-5L10.5.25`.

## Required behavior

- Compute exact axis-aligned bounds for every segment.
- Include closepath (`Z`) line segments from the current point to the active subpath start.
- Quadratic and cubic Bezier bounds must include interior extrema, not only endpoints.
- Convert relative coordinates to absolute coordinates before measuring.
- Normalize the path into the viewport by applying a uniform positive scale and translation. The original bounds should fit inside the rectangle after subtracting `padding` on each side. Preserve aspect ratio and center the shorter dimension within the padded viewport.
- Degenerate width or height is allowed. If both dimensions are zero, use scale `1`. If exactly one dimension is zero, scale from the non-zero dimension.
- The normalized path may use only uppercase `M`, `L`, `C`, `Q`, and `Z`; convert `H` and `V` to `L`.

## Output JSON

Write exactly one JSON object:

```json
{
  "bounds": {"min_x": 0, "min_y": 0, "max_x": 10, "max_y": 5, "width": 10, "height": 5},
  "normalized_path": "M10 25 L90 25 L90 65 Z",
  "scale": 8,
  "translate": {"x": 10, "y": 25},
  "commands": 4
}
```

Round every numeric output, including coordinates in `normalized_path`, to `precision` decimal places. Strip unnecessary trailing zeroes and decimal points in the path string. `commands` is the number of emitted normalized commands.

On malformed input or unsupported commands, write nothing to the output path and exit `2`.
