<!-- harbor-task protobuf-wire-presence-upgrader -->
## Job

Replace the dummy implementation in `/workspace/protowire/upgrade.py` with a real Protocol buffer wire presence upgrade engine.

Repair a protobuf wire decoder that preserves unknown fields while applying presence semantics. The CLI contract is:

```bash
python -m protowire.upgrade INPUT.json OUTPUT.json
```

The verifier runs pytest with the system-wide Python interpreter installed in the task image. Use only the Python standard library. Keep the implementation inside `/workspace/protowire/upgrade.py`.

## Input JSON

The top-level input is a JSON object. `schema` maps field numbers to `{name, type, repeated}`. Supported types are `uint`, `sint`, `bool`, `fixed32`, `fixed64`, `bytes`, `string`, and `packed_uint`. `wire_hex` is the encoded byte stream as hex.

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
- `summary` has integer `known_fields`, `unknown_fields`, `error_count`, and `bytes_consumed`.
- `items` is sorted by field number; known records are `{"field": int, "name": str, "value": value}` and unknown records use name `"<unknown>"` with raw hex value.
- `errors` is a list of `{"code": str, "path": str, "detail": str}` records in deterministic discovery order.

## Required Behavior

- Decode protobuf-style varint tags into field number and wire type.
- Wire types 0, 1, 2, and 5 are supported; other wire types emit `unknown_wire_type`.
- Truncated varints, fixed-width values, or length-delimited fields emit `truncated_field`.
- `sint` values use ZigZag decoding.
- `string` values are UTF-8 decoded; `bytes` values are lower-case hex.
- `packed_uint` decodes repeated varints from a length-delimited payload.
- `repeated: append` accumulates values, `repeated: packed` extends a list, and other modes keep the last value.
- Unknown fields are preserved in output as raw hex records.

## Determinism

- All output arrays must use the ordering stated above; do not rely on hash iteration order.
- All numeric summary values are integers.

## Exit

- Exit `0` for a parseable top-level JSON object after writing `OUTPUT.json`, even if `valid` is `false`.
- Exit `2` for the wrong argument count or unparseable/non-object input JSON. In those cases do not create the output JSON.
