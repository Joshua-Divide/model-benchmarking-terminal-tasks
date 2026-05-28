# MIDI Tempo Quantizer

The module at `/workspace/midiq/quantize.py` is a stub. Replace it with a JSON
CLI that quantizes a symbolic MIDI tempo map and note schedule. The verifier
uses the system-wide Python and pytest installed in the image.

## CLI

```
python -m midiq.quantize INPUT.json OUTPUT.json
```

Return `0` for readable JSON payloads. Return `2` only for unreadable JSON or a
wrong CLI shape.

## Input schema

```json
{
  "ppq": 480,
  "tempo_grid": 120,
  "note_grid": 60,
  "default_us_per_quarter": 500000,
  "tempos": [{"id": "t1", "tick": 119, "us_per_quarter": 600000}],
  "notes": [{"id": "n1", "tick": 61, "duration": 121, "pitch": 64}]
}
```

Ticks are integer MIDI ticks. `ppq` is pulses per quarter note. Quantize a tick
to the nearest multiple of the relevant grid; ties round upward. Tempos use
`tempo_grid`; note starts and note ends use `note_grid` independently, so the
quantized duration is `quantized_end_tick - quantized_start_tick`.

If no tempo event quantizes to tick `0`, insert one at tick `0` using
`default_us_per_quarter` (or `500000` when absent). If several tempo events
quantize to the same tick, keep the last one in original input order. Output
tempo events sorted by tick.

## Time conversion

For each quantized note, compute `start_seconds` and `end_seconds` from the
quantized tempo map. A tempo event at tick `T` affects time starting at `T`.
Round seconds to six decimal places in JSON. `drift_ticks` is the quantized
start tick minus the original note start tick.

## Output schema

```json
{
  "tempo_map": [{"tick": 0, "us_per_quarter": 500000, "bpm": 120.0}],
  "notes": [
    {
      "id": "n1",
      "pitch": 64,
      "tick": 60,
      "duration": 120,
      "start_seconds": 0.0625,
      "end_seconds": 0.1875,
      "drift_ticks": -1
    }
  ],
  "errors": [],
  "valid": true
}
```

Error entries are `{"id": "...", "kind": "...", "detail": "..."}`. Use
`invalid_tempo` for malformed tempo events and `invalid_note` for malformed
notes. Invalid records are omitted from their output sections. `valid` is
`true` iff no errors were emitted.
