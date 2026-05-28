# Seismology Phase Picker

The phase-picking CLI in `/workspace/phasepicker/pick.py` is currently a no-op. Fix it so it reads three-component waveform samples, computes STA/LTA triggers, and emits deterministic P and S picks.

Run shape, using the system-wide Python installed in the image:

```bash
python -m phasepicker.pick /workspace/input.json /workspace/output.json
```

The input file is a JSON object with this schema:

```json
{
  "sampling_hz": 100.0,
  "config": {
    "sta_seconds": 0.5,
    "lta_seconds": 4.0,
    "trigger_on": 3.5,
    "trigger_off": 1.2,
    "s_min_after_p_seconds": 0.8
  },
  "stations": [
    {
      "id": "STA01",
      "start_time": 1700000000.0,
      "channels": {
        "Z": [0.0, 0.1, -0.2],
        "N": [0.0, 0.0, 0.3],
        "E": [0.0, 0.0, 0.4]
      }
    }
  ]
}
```

All sample arrays contain JSON numbers. `start_time` is optional and defaults to `0.0`. `sampling_hz`, config values, and sample values must be finite. `lta_seconds` must produce more samples than `sta_seconds`.

For each station:

- The P characteristic is `abs(Z[i])`.
- The S characteristic is `sqrt(N[i]^2 + E[i]^2)`.
- Convert windows with `round(seconds * sampling_hz)` and require at least one STA sample.
- At sample `i`, the STA average uses characteristic samples `i - sta_samples + 1` through `i`, inclusive.
- The LTA average uses the immediately preceding samples `i - lta_samples + 1` through `i - sta_samples`, inclusive.
- A ratio before enough LTA history exists is `0.0`.
- If the LTA average is zero, the ratio is `1000000000000.0` when the STA average is positive, otherwise `0.0`.
- The P pick is the first vertical sample whose ratio is at least `trigger_on`.
- The S pick is the first horizontal sample whose ratio is at least `trigger_on` at or after `P sample + round(s_min_after_p_seconds * sampling_hz)`. If there is no P pick, emit no S pick.
- `trigger_off` is validated and may be used to end trigger groups, but only the first P and first eligible S pick are emitted.
- P polarity is `"up"` when `Z[p_sample] > 0`, `"down"` when `Z[p_sample] < 0`, and `"undetermined"` when it is exactly zero. S polarity is always `"undetermined"`.

The success output JSON must be:

```json
{
  "ok": true,
  "errors": [],
  "picks": [
    {
      "station": "STA01",
      "phase": "P",
      "sample": 123,
      "time": 1700000001.23,
      "snr": 4.2,
      "polarity": "up"
    }
  ],
  "station_metrics": [
    {
      "station": "STA01",
      "p_found": true,
      "s_found": false,
      "max_vertical_ratio": 4.2,
      "max_horizontal_ratio": 1.1
    }
  ]
}
```

Stations are processed in input order. For a station with both picks, emit P before S. All reported numbers must be rounded to six decimal places.

On invalid input, still write JSON and exit normally with:

```json
{
  "ok": false,
  "errors": [{"code": "bad_schema", "message": "human-readable detail"}],
  "picks": [],
  "station_metrics": []
}
```

Use these error codes where applicable: `bad_schema`, `bad_sampling_rate`, `bad_config`, `duplicate_station`, and `bad_channels`. Do not use third-party runtime packages or network access.
