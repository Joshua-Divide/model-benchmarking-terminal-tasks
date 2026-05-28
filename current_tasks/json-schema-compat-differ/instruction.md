<!-- harbor-task json-schema-compat-differ -->
## Task

The compatibility differ at `/workspace/schemacompat/diff.py` is a placeholder. Replace it with a real backwards-compatibility checker for the JSON Schema subset described below.

The CLI must remain:

```bash
python -m schemacompat.diff OLD_SCHEMA.json NEW_SCHEMA.json OUTPUT.json
```

The validator uses the system-wide Python interpreter installed in the container. Use only the standard library. Keep the implementation inside `/workspace/schemacompat/diff.py`.

## Supported schema subset

Schemas are JSON objects. The differ must understand these keywords:

- `type`: string or list of strings.
- `properties`: object whose values are schemas.
- `required`: array of property names.
- `additionalProperties`: boolean or schema object. Omitted means `true`.
- `enum`: array of JSON scalar values.
- `const`: JSON scalar value.
- Numbers: `minimum`, `exclusiveMinimum`, `maximum`, `exclusiveMaximum`, `multipleOf`.
- Strings: `minLength`, `maxLength`, `pattern`, `format`.
- Arrays: `items` as a single schema, `minItems`, `maxItems`, `uniqueItems`.

Unknown keywords may be ignored.

## Compatibility rules

The new schema is compatible only if every instance accepted by the old schema is still accepted by the new schema. Emit a breaking change whenever the new schema narrows the accepted instance set. Emit a warning when a constraint is removed or loosened but compatibility is not broken.

Required behavior:

- Type sets: every old type must be present in the new type set. Adding accepted types is a warning, removing accepted types is breaking.
- `required`: adding a required property is breaking. Removing a required property is a warning.
- Shared properties are compared recursively at path `/properties/<name>`.
- If a property existed in the old schema but not in the new schema, it is breaking only when the new object has `additionalProperties: false`; otherwise warn that the property schema was removed.
- If the old schema allowed additional properties and the new schema closes the object with `additionalProperties: false`, emit `closed_object` at that object path.
- If both schemas use object-valued `additionalProperties`, compare those schemas recursively at `/additionalProperties`.
- `enum`: every old enum value must still be allowed. Removing values is breaking; adding values is a warning.
- Adding `enum` or `const` where the old schema had neither is breaking.
- Numeric lower bounds cannot increase and upper bounds cannot decrease. Tightening exclusivity at the same bound is breaking. Loosening/removing a numeric bound is a warning. `multipleOf` can only be added or increased to a multiple of the old value when that narrows accepted values, so treat changed or newly added `multipleOf` as breaking and removed `multipleOf` as a warning.
- `minLength` and `minItems` cannot increase; `maxLength` and `maxItems` cannot decrease.
- Adding or changing `pattern`, `format`, or `uniqueItems: true` is breaking. Removing them or changing `uniqueItems` from true to false is a warning.
- `items` schemas are compared recursively at `/items`.

## Output JSON

Write exactly one JSON object:

```json
{
  "compatible": false,
  "breaking_changes": [
    {"path": "/properties/id", "kind": "type_narrowed", "detail": "removed accepted types: integer"}
  ],
  "warnings": [
    {"path": "/", "kind": "type_widened", "detail": "added accepted types: null"}
  ],
  "summary": {"breaking_count": 1, "warning_count": 1}
}
```

`path` is a JSON-pointer-like schema path. Use `/` for the root. Escape `~` as `~0` and `/` as `~1` inside path tokens. Sort `breaking_changes` and `warnings` by `path`, then `kind`, then `detail`.

## CLI contract

On success, read the two input JSON files, write the output file as UTF-8 JSON with sorted keys, indentation, and a trailing newline, print nothing, and exit `0`.

For malformed JSON, non-object schemas, or a missing argument, write nothing to the output path when possible and exit `2`.
