<!-- harbor-task telemetry-rollover-sessionizer -->
## Job

Replace the dummy implementation in `/workspace/telemetryroll/sessionize.py` with a real Telemetry rollover sessionization engine.

Repair a telemetry sessionizer that normalizes rolling counters and query windows. The CLI contract is:

```bash
python -m telemetryroll.sessionize INPUT.json OUTPUT.json
```

The verifier runs pytest with the system-wide Python interpreter installed in the task image. Use only the Python standard library. Keep the implementation inside `/workspace/telemetryroll/sessionize.py`.

## Input JSON

The top-level input is a JSON object. `modulus` is the sequence wrap modulus. `events` contains `id`, `seq`, `timestamp`, `duration`, and optional `reset`. `windows` is a list of half-open `[start, end]` query windows.

## Output JSON

The command must write exactly one JSON object to `OUTPUT.json` with these top-level fields:

```json
{
  "valid": true,
  "summary": {},
  "items": [],
  "errors": []
}
```

- `valid` is `true` exactly when there are no fatal or data-quality errors for the documented rules, otherwise `false` unless a rule explicitly says a warning remains valid.
- `summary` has integer `event_count`, `discontinuities`, `gaps`, and `overlaps`.
- `items` has `{"id": str, "absolute_seq": int, "discontinuity": int, "start": int, "end": int, "windows": [int, ...]}` in timestamp order.
- `errors` is a list of `{"code": str, "path": str, "detail": str}` records in deterministic discovery order.

## Required Behavior

- Events are processed by timestamp and then id.
- A sequence decrease larger than half the modulus is treated as wraparound.
- `reset: true` starts a new discontinuity and resets wrap tracking.
- A non-reset absolute sequence not exactly one after the previous event emits `sequence_gap`.
- Intervals are `[timestamp, timestamp + duration)`.
- Overlapping intervals within the same discontinuity emit `timestamp_overlap`.
- Window membership is reported for every query window that overlaps the event interval.
- The summary counts discontinuity resets, sequence gaps, and timestamp overlaps.

## Determinism

- All output arrays must use the ordering stated above; do not rely on hash iteration order.
- All numeric summary values are integers.

## Exit

- Exit `0` for a parseable top-level JSON object after writing `OUTPUT.json`, even if `valid` is `false`.
- Exit `2` for the wrong argument count or unparseable/non-object input JSON. In those cases do not create the output JSON.
