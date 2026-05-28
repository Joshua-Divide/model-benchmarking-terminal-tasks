# Kalman Track Association Gater

The tracker association CLI in `/workspace/kalmangate/associate.py` is a broken placeholder. Fix it so the command below reads a JSON frame, predicts constant-velocity tracks to the frame time, gates detections with a 2D Kalman innovation covariance, and writes the deterministic association report.

Run shape, using the system-wide Python installed in the image:

```bash
python -m kalmangate.associate /workspace/input.json /workspace/output.json
```

The input file is a JSON object with this schema:

```json
{
  "time": 12.5,
  "gating": {
    "mahalanobis2": 9.21,
    "process_variance": 0.0,
    "max_abs_residual": [100.0, 100.0]
  },
  "tracks": [
    {
      "id": "T1",
      "t": 10.0,
      "state": [x, y, vx, vy],
      "covariance": [[p00, p01, p02, p03], [p10, p11, p12, p13], [p20, p21, p22, p23], [p30, p31, p32, p33]]
    }
  ],
  "detections": [
    {
      "id": "D1",
      "z": [x, y],
      "covariance": [[r00, r01], [r10, r11]]
    }
  ]
}
```

`process_variance` is optional and defaults to `0.0`. `max_abs_residual` is optional and defaults to no axis limit. All ids are strings and must be unique within their section. Numeric arrays must contain JSON numbers only.

For each track, predict from `track.t` to top-level `time` using state order `[x, y, vx, vy]`, constant-velocity transition `x += vx * dt`, `y += vy * dt`, and covariance `P' = F P F^T + Q`. `F` is the standard constant-velocity matrix. `Q` uses scalar process variance `q`:

```text
[[dt^4/4*q, 0, dt^3/2*q, 0],
 [0, dt^4/4*q, 0, dt^3/2*q],
 [dt^3/2*q, 0, dt^2*q, 0],
 [0, dt^3/2*q, 0, dt^2*q]]
```

For every track/detection pair, compute residual `detection.z - predicted_position`, innovation covariance `S = H P' H^T + R` where `H` selects `x,y`, and Mahalanobis squared distance `residual^T S^-1 residual`. A candidate is accepted only when the Mahalanobis squared distance is less than or equal to `gating.mahalanobis2` and both absolute residual components are within `max_abs_residual`.

Assignments are one-to-one. Among accepted candidates, choose the assignment set with the largest number of pairs; break ties by the smallest total unrounded Mahalanobis squared distance; break any remaining ties lexicographically by `(track_id, detection_id)` pairs. Candidate rows are emitted in input track order, then input detection order. Unassigned track and detection ids use input order.

The output JSON on success must be:

```json
{
  "ok": true,
  "errors": [],
  "assignments": [
    {
      "track_id": "T1",
      "detection_id": "D1",
      "mahalanobis2": 0.125,
      "residual": [0.5, -0.25],
      "predicted": [10.0, 4.0]
    }
  ],
  "unassigned_tracks": ["T2"],
  "unassigned_detections": ["D9"],
  "candidates": [
    {
      "track_id": "T1",
      "detection_id": "D1",
      "mahalanobis2": 0.125,
      "residual": [0.5, -0.25],
      "accepted": true,
      "reason": "accepted"
    }
  ]
}
```

All reported floating-point values must be rounded to six decimal places. Candidate `reason` is `"accepted"`, `"position_delta"` when an axis residual limit rejects the pair, or `"mahalanobis"` when the Mahalanobis gate rejects the pair.

On invalid input, still write JSON and exit normally with:

```json
{
  "ok": false,
  "errors": [{"code": "bad_schema", "message": "human-readable detail"}],
  "assignments": [],
  "unassigned_tracks": [],
  "unassigned_detections": [],
  "candidates": []
}
```

Use these error codes where applicable: `bad_schema`, `duplicate_track`, `duplicate_detection`, `bad_covariance`, and `singular_innovation`. Do not read from the network or use third-party runtime packages.
