<!-- harbor-task warehouse-wave-picker -->
## Task

The warehouse wave picker at `/workspace/wavepicker/pick.py` is a placeholder. Replace it with an exact deterministic picker for small outbound wave-planning instances.

The CLI must remain:

```bash
python -m wavepicker.pick INPUT.json OUTPUT.json
```

The validator runs with the system-wide Python interpreter. Use only the standard library. Keep the implementation inside `/workspace/wavepicker/pick.py`.

## Input JSON

```json
{
  "now": "2026-05-21T09:00:00Z",
  "pickers": [
    {"id": "P1", "zones": ["A", "B"], "capacity_units": 20, "max_lines": 4}
  ],
  "orders": [
    {
      "id": "O1",
      "priority": 3,
      "deadline": "2026-05-21T12:00:00Z",
      "lines": [{"sku": "S1", "qty": 2, "zone": "A"}]
    }
  ]
}
```

An order's `units` is the sum of positive `qty` values. Its `lines` count is the number of line objects. Its `zones` set is the set of line zones.

## Required behavior

- An order can be assigned to at most one picker.
- A picker can receive an order only when every order zone is in the picker's `zones`.
- The sum of assigned units must be less than or equal to `capacity_units`.
- The sum of assigned line counts must be less than or equal to `max_lines`.
- Empty waves are omitted.
- Maximize the global objective across all pickers:
  1. Higher total score.
  2. Higher number of assigned orders.
  3. Lower total assigned units.
  4. Lexicographically smaller sorted list of assigned order IDs.
- Order score is `priority * 1000 + urgency + units`, where `urgency = max(0, 480 - minutes_until_deadline)`. Overdue orders therefore have urgency greater than `480`.
- Timestamps are UTC ISO-8601 strings ending in `Z`.

## Output JSON

Write exactly one JSON object:

```json
{
  "waves": [
    {"picker": "P1", "orders": ["O1"], "units": 2, "lines": 1, "zones": ["A"], "score": 3202}
  ],
  "unassigned": [
    {"order": "O2", "reason": "unsupported_zone"}
  ],
  "summary": {"assigned_orders": 1, "unassigned_orders": 1, "wave_count": 1, "total_score": 3202}
}
```

Sort waves by picker ID. Sort order IDs within each wave. Sort `zones` within each wave. Sort unassigned records by order ID.

Unassigned reason rules:

- `unsupported_zone`: no picker supports all order zones.
- `too_large`: at least one picker supports all order zones, but every such picker is individually too small by units or line count.
- `not_selected`: the order was feasible for at least one picker by itself but was left out by the global optimum.

On malformed input, duplicate order or picker IDs, non-positive quantities, or bad timestamps, write nothing and exit `2`.
