<!-- harbor-task data-center-maintenance-orderer -->
## Job

Replace the dummy implementation in `/workspace/maintorder/order.py` with a real Data-center maintenance ordering engine.

Repair a maintenance orderer that handles disabled assets and soft sequencing constraints. The CLI contract is:

```bash
python -m maintorder.order INPUT.json OUTPUT.json
```

The verifier runs pytest with the system-wide Python interpreter installed in the task image. Use only the Python standard library. Keep the implementation inside `/workspace/maintorder/order.py`.

## Input JSON

The top-level input is a JSON object. `nodes` is a list of ids. `disabled` removes nodes and incident edges. `edges` contains `from`, `to`, and `kind` (`hard` or `soft`).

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
- `summary` has integer `node_count`, `hard_edges`, `soft_edges_used`, and `soft_edges_dropped`.
- `items` is the topological order as `{"position": int, "id": str}`.
- `errors` is a list of `{"code": str, "path": str, "detail": str}` records in deterministic discovery order.

## Required Behavior

- Disabled nodes and incident edges are ignored.
- Edges that reference unknown active nodes emit `unknown_node`.
- Hard edges are mandatory and a hard-edge cycle emits `hard_cycle`.
- Soft edges are considered in input order after hard edges.
- A soft edge that would introduce a cycle is dropped and emits `soft_edge_dropped`.
- Lexicographically smallest ready node is chosen to make ordering deterministic.
- `valid` remains true for dropped soft edges but false for unknown nodes or hard cycles.
- The output order includes every active node exactly once when there is no hard cycle.

## Determinism

- All output arrays must use the ordering stated above; do not rely on hash iteration order.
- All numeric summary values are integers.

## Exit

- Exit `0` for a parseable top-level JSON object after writing `OUTPUT.json`, even if `valid` is `false`.
- Exit `2` for the wrong argument count or unparseable/non-object input JSON. In those cases do not create the output JSON.
