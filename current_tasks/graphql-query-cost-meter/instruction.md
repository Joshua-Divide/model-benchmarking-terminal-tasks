<!-- harbor-task graphql-query-cost-meter -->
## Job

Replace the dummy implementation in `/workspace/gqlcost/meter.py` with a real GraphQL-style query cost meter. The CLI is:

```bash
python -m gqlcost.meter INPUT.json OUTPUT.json
```

The verifier runs this with the container's system-wide Python. Use only the standard library. Keep the implementation inside `/workspace/gqlcost/meter.py`.

## Input JSON

```json
{
  "schema": {
    "types": {
      "Query": {
        "kind": "object",
        "fields": {
          "users": {"type": "User", "cost": 10, "list": true, "multiplier_arg": "limit"},
          "stats": {"type": "Stats", "cost": 4, "list": false, "multiplier_arg": null}
        }
      },
      "User": {
        "kind": "object",
        "fields": {
          "id": {"type": "ID", "cost": 1, "list": false, "multiplier_arg": null},
          "posts": {"type": "Post", "cost": 3, "list": true, "multiplier_arg": "first"}
        }
      },
      "Post": {"kind": "object", "fields": {"title": {"type": "String", "cost": 1, "list": false, "multiplier_arg": null}}},
      "Stats": {"kind": "object", "fields": {"count": {"type": "Int", "cost": 1, "list": false, "multiplier_arg": null}}}
    }
  },
  "query": {
    "operation": "query",
    "depth_cap": 5,
    "selection": [
      {"name": "users", "args": {"limit": 5}, "alias": null, "selections": [
        {"name": "id"},
        {"fragment_spread": "userBody"}
      ]}
    ],
    "fragments": {
      "userBody": {
        "on": "User",
        "selections": [
          {"name": "posts", "args": {"first": 10}, "selections": [
            {"name": "title"}
          ]}
        ]
      }
    }
  }
}
```

Schema rules:

- `schema.types[T].kind` is `"object"` for object types. Scalar types (`Int`, `String`, `ID`, etc.) need not appear in `types`; any field whose `type` is not in `types` is treated as a scalar.
- For each field: `cost` is a non-negative integer, `list` is a boolean, and `multiplier_arg` is the name of the argument that supplies the size multiplier (or `null` for non-list fields). For list fields `multiplier_arg` must be a non-empty string.
- The root operation type for `operation == "query"` is `Query`; for `operation == "mutation"` it is `Mutation`. If the root type is not in `schema.types`, exit with status `2`.

Selection rules:

- A field selection has shape `{"name": <str>, "args": <object>, "alias": <str|null>, "selections": [<selection>...]}`. `args` and `alias` may be omitted (then defaulted to `{}` and `null`). `selections` may be omitted for scalar leaves (defaulted to `[]`).
- A fragment spread has shape `{"fragment_spread": <name>}` and is replaced inline by the fragment's selections at evaluation time. The fragment's `on` must equal the parent object type, otherwise emit a `fragment_type_mismatch` error.

## Output JSON

```json
{
  "valid": true,
  "total_cost": 0,
  "max_depth": 0,
  "field_costs": [
    {"path": "users", "cost": 50}
  ],
  "errors": []
}
```

When the query is invalid, `valid` is `false`, `total_cost` is the integer total computed so far (treat fields that errored as contributing only their base cost, not multiplied), and `errors` is non-empty.

`field_costs`:

- One entry per field selection at every depth, in **query traversal order**. Aliases produce a path component using the alias instead of the field name (`users { posts as recent { ... } }` → path `users.recent`). Fragments are inlined but contribute no path component of their own.
- `cost` is the *fully multiplied* contribution of that field, i.e. `field.cost * effective_multiplier + sum_of_child_contributions`, where the effective multiplier is the product of all enclosing list multipliers including this field's own if it is a list.

`max_depth` is the maximum number of field selections from the root to any leaf along any path, after fragments have been expanded. Scalar leaves count as `1` (not `0`). The top of the query is depth `1`.

## Cost formula

For a field `f` at depth `d` with effective enclosing multiplier `M`:

- `own_contribution = f.cost * M * (m if f.list else 1)` where `m` is the multiplier argument value (an integer ≥ `1`). If `f.list` is true and `m` is missing or `< 1`, emit `missing_multiplier` and skip the multiplication step for this subtree (but still add `f.cost * M` to the total).
- The subtree multiplier passed down to each child is `M * m` if `f.list`, otherwise `M`.
- `total_contribution = own_contribution + sum of children's total_contribution`.

The query's `total_cost` is the sum of every top-level field's `total_contribution`.

## Error kinds

- `unknown_field` — `name` is not present in the parent type's `fields`. `path` is the parent path plus the unknown field name. `detail` is the field name. The unknown field contributes nothing further to the cost and is not recursed into.
- `unknown_fragment` — fragment spread references an undefined fragment.
- `fragment_type_mismatch` — fragment `on` type does not equal the type at the current position.
- `fragment_cycle` — fragment spread chain contains a cycle. `detail` is the cycle path joined by `->`.
- `missing_multiplier` — list field requires a multiplier argument that is missing or not a positive integer.
- `depth_exceeded` — a field selection lies deeper than `query.depth_cap`. Report once with `path` being the deepest valid path before the cap was breached. Stop recursing past the cap.

Errors are emitted in traversal order. A field that triggers `unknown_field`, `unknown_fragment`, `fragment_type_mismatch`, or `fragment_cycle` does not generate a `field_costs` entry for itself.

## Determinism

- `field_costs` follows query traversal order (depth-first, in the order selections appear, with fragments inlined at the point of the spread).
- `errors` follows the same traversal order.
- `total_cost` and `max_depth` are integers.

## Exit

- `0` on success (regardless of `valid`).
- `2` on unparseable input (missing top-level keys, missing root type, non-object schema/types). No output is written.
