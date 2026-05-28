# G-Code Path Compactor

Read a sequence of G-code lines, maintain modal state across them, validate
arc geometry, and compact runs of collinear linear moves into single moves.
The starter at `/workspace/gcodec/compact.py` is a stub. Replace it. Tests
live in `/workspace/tests/`. The verifier writes `1` (pass) or `0` (fail)
to `/logs/verifier/reward.txt`.


The verifier runs pytest with the system-wide Python interpreter installed in the task image. Use only the Python standard library.

## CLI

```
python -m gcodec.compact INPUT.json OUTPUT.json
```

Exit code `0` on any well-formed input. Exit code `2` only on unreadable
JSON.

## Input schema

```json
{
  "lines": [
    "G0 X10 Y10",
    "G1 X20 Y10",
    "G1 X30 Y10",
    "G1 X30 Y20",
    "G2 X40 Y20 I5 J0"
  ],
  "tolerance": {"collinear_deg": 0.5, "radius_tol": 0.01}
}
```

- Supported codes: `G0` (rapid), `G1` (linear feed), `G2` (clockwise arc),
  `G3` (counter-clockwise arc).
- Arguments: `X`, `Y`, `Z` (positions, floats), `I`, `J` (arc center
  offsets, floats — relative to the move's start), `F` (feedrate, float —
  modal).
- Lines are case-insensitive but normalized to uppercase in output.

## Modal state

The machine tracks `(X, Y, Z, F)`. A line that omits an axis preserves the
prior value of that axis. The first line must set all of `X` and `Y`, but
not necessarily `Z`. A line referencing an unset axis before any value has
been provided produces a `missing_modal_state` error and that line is
dropped from the compacted output but does not stop subsequent processing.

## Arc validation (G2/G3)

For a G2/G3 line:

- Compute `r_start = sqrt(I^2 + J^2)`.
- Center absolute position is `(start_x + I, start_y + J)`.
- `r_end = sqrt((end_x - center_x)^2 + (end_y - center_y)^2)`.
- If `abs(r_start - r_end) > tolerance.radius_tol`, emit
  `arc_radius_mismatch` and *keep* the arc in the output anyway (the user
  will inspect).

## Collinear merge

Two consecutive `G1` moves `A` and `B` are *collinear* iff:

- The direction vector of `A` (from its start to its end) makes an angle
  with the direction vector of `B` of less than `tolerance.collinear_deg`
  degrees.
- Both moves share the same `F` (or both omit it).
- Neither move involves a Z change while the other does not — i.e. either
  both change Z by the same direction sign, or neither does.

When `A` and `B` are collinear, replace them with a single `G1` ending at
`B`'s endpoint with `B`'s arguments. Merge is greedy — keep merging as long
as the next G1 stays collinear with the *current* combined direction
(direction of the merged move).

Runs of G1 separated by G0/G2/G3 are not merged across the boundary.

## Output schema

```json
{
  "compacted": ["G0 X10 Y10", "G1 X30 Y10", "G1 X30 Y20", "G2 X40 Y20 I5 J0"],
  "stats": {"input_lines": 5, "output_lines": 4, "moves_merged": 1, "arcs_validated": 1},
  "errors": [],
  "valid": true
}
```

- `compacted` lines are uppercased and have arguments in the canonical order
  `X Y Z I J F`, separated by single spaces.
- `moves_merged` counts how many *adjacent* pairs got merged (so `n`
  consecutive collinear segments collapsing into 1 contributes `n-1`).
- `arcs_validated` counts arcs whose radius check passed (errors don't
  count).
- `input_lines` is the number of lines in the input.
- `output_lines` is the number of lines in `compacted`.

## Errors

- `invalid_line`: the line cannot be parsed as `G[0-3]` followed by
  whitespace-separated `[XYZIJF]<number>` tokens (numbers may have signs and
  decimals).
- `unsupported_gcode`: a G-code other than G0/G1/G2/G3 (e.g. G17, M3).
- `arc_radius_mismatch`: as above.
- `missing_modal_state`: as above.

`valid` is `true` iff `errors` is empty.
