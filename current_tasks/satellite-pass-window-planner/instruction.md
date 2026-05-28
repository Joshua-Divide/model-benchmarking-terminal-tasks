<!-- harbor-task satellite-pass-window-planner -->
## Task

The pass planner at `/workspace/satpass/plan.py` is a placeholder. Replace it with a deterministic satellite visibility-window planner from sampled elevation data.

The CLI must remain:

```bash
python -m satpass.plan INPUT.json OUTPUT.json
```

The validator runs the command with the system-wide Python interpreter. Use only the standard library. Keep the implementation inside `/workspace/satpass/plan.py`.

## Input JSON

```json
{
  "min_duration_sec": 120,
  "merge_gap_sec": 60,
  "sites": [{"id": "BLR", "min_elevation": 10}],
  "satellites": [{"id": "SAT-A", "priority": 5}],
  "samples": [
    {"site": "BLR", "satellite": "SAT-A", "t": "2026-05-21T00:00:00Z", "elevation": 0, "azimuth": 90}
  ]
}
```

`min_duration_sec` and `merge_gap_sec` default to `0`. Site thresholds default to `0`, and satellite priority defaults to `0`.

## Required behavior

- Group samples by `(site, satellite)` and sort by timestamp.
- Timestamps are UTC ISO-8601 values ending in `Z`.
- A pass window is any continuous interval where elevation is greater than or equal to that site's `min_elevation`.
- For adjacent samples that cross the threshold, compute the crossing time by linear interpolation.
- A sample exactly on the threshold counts as visible.
- Merge windows for the same `(site, satellite)` when the gap between them is less than or equal to `merge_gap_sec`.
- Drop merged windows whose duration is less than `min_duration_sec`.
- For each pass, report the highest sampled elevation inside the merged interval. If tied, use the earliest sample.
- `azimuth_at_peak` is the azimuth of the peak sample.
- Report conflicts for passes at the same site when their time intervals overlap by a positive number of seconds.

## Output JSON

Write exactly one JSON object:

```json
{
  "passes": [
    {
      "id": "BLR|SAT-A|2026-05-21T00:01:00Z",
      "site": "BLR",
      "satellite": "SAT-A",
      "start": "2026-05-21T00:01:00Z",
      "end": "2026-05-21T00:05:00Z",
      "duration_sec": 240,
      "peak_elevation": 42.5,
      "peak_time": "2026-05-21T00:03:00Z",
      "azimuth_at_peak": 135,
      "priority": 5
    }
  ],
  "conflicts": [
    {"site": "BLR", "first": "BLR|SAT-A|...", "second": "BLR|SAT-B|...", "overlap_sec": 90}
  ],
  "summary": {"pass_count": 1, "conflict_count": 1, "site_count": 1, "satellite_count": 1}
}
```

Sort `passes` by `start`, then `site`, then descending `priority`, then `satellite`. Sort `conflicts` by `site`, then `first`, then `second`. Output UTF-8 JSON with indentation, sorted keys, and a trailing newline. On malformed input, write nothing and exit `2`.
