<!-- harbor-task crdt-orset-delta-reconciler -->
## Job

Replace the dummy implementation in `/workspace/orsetfix/reconcile.py` with a real CRDT observed-remove set reconciliation engine.

Repair a causal OR-set reconciler that must distinguish observed deletes from concurrent adds. The CLI contract is:

```bash
python -m orsetfix.reconcile INPUT.json OUTPUT.json
```

The verifier runs pytest with the system-wide Python interpreter installed in the task image. Use only the Python standard library. Keep the implementation inside `/workspace/orsetfix/reconcile.py`.

## Input JSON

The top-level input is a JSON object. `adds` is a list of add records with `id`, `element`, and `dot` (`[replica, positive_counter]`). `removes` is a list with `element`, optional explicit `dots`, and a vector-clock `seen` object. `frontier` is the compaction vector clock.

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
- `summary` has integer `live_elements`, `live_tags`, `removed_tags`, and `compactable_tags`.
- `items` contains live elements sorted by `element`; each item is `{"element": str, "dots": ["replica:counter", ...]}` with sorted dots.
- `errors` is a list of `{"code": str, "path": str, "detail": str}` records in deterministic discovery order.

## Required Behavior

- Reject malformed add dots and duplicate add dots with `bad_dot` or `duplicate_dot` errors.
- A remove affects only adds for the same `element`.
- A remove tombstones an add when the add dot is explicitly listed in `dots`.
- A remove also tombstones an add when `seen[replica] >= counter` for that add dot.
- Concurrent adds not covered by the remove vector clock remain live.
- A removed tag is compactable only when `frontier[replica] >= counter`.
- Live output is grouped by element and sorted deterministically.
- `valid` is false exactly when the error list is non-empty.

## Determinism

- All output arrays must use the ordering stated above; do not rely on hash iteration order.
- All numeric summary values are integers.

## Exit

- Exit `0` for a parseable top-level JSON object after writing `OUTPUT.json`, even if `valid` is `false`.
- Exit `2` for the wrong argument count or unparseable/non-object input JSON. In those cases do not create the output JSON.
