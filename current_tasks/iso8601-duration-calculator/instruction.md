# ISO-8601 Duration Calculator

Evaluate add/subtract/compare operations over ISO-8601 durations against
UTC anchors. The starter at `/workspace/isodur/calc.py` is a stub. Replace
it. Tests live in `/workspace/tests/`. The verifier writes `1` (pass) or
`0` (fail) to `/logs/verifier/reward.txt`.


The verifier runs pytest with the system-wide Python interpreter installed in the task image. Use only the Python standard library.

## CLI

```
python -m isodur.calc INPUT.json OUTPUT.json
```

Exit code `0` on any well-formed payload. Exit code `2` only on unreadable
JSON.

## Input schema

```json
{
  "operations": [
    {"id": "op1", "op": "add", "anchor": "2024-01-31T00:00:00Z", "duration": "P1M"},
    {"id": "op2", "op": "subtract", "anchor": "2024-04-01T12:00:00Z", "duration": "PT1H30M"},
    {"id": "op3", "op": "compare", "a": "P1D", "b": "PT24H"}
  ]
}
```

`anchor` is always UTC (`Z` suffix). No timezone math.

## Duration grammar

```
P[nY][nM][nW][nD][T[nH][nM][nS]]
```

- Each `n` is a non-negative integer (no fractional). All units optional,
  but at least one must be present. The `T` separator is required iff any
  of H/M/S is present.
- A duration is **calendar-bearing** if it has any `Y`, `M` (months — the
  one before `T`), or `W` part. (Yes, `W` is treated as calendar here
  because tests will lump it with calendar for compare purposes.)
- A duration is **pure-time** if it has only `D`, `H`, `M` (after T), `S`.

Yes, the `M` ambiguity is real: before `T` it means months, after `T` it
means minutes. Your parser must distinguish.

## Add / subtract semantics

Apply parts in this order: years, months, weeks, days, hours, minutes,
seconds.

- Year/month arithmetic adjusts the calendar fields directly. If the
  resulting `day` is invalid for the resulting month (e.g. Jan 31 + 1
  month → Feb 31), clamp to the last day of the month.
- Week → add 7 days each.
- Day/H/M/S → straight arithmetic on the UTC datetime.

For `subtract`, negate the duration and add. Calendar clamping uses the
same rule (subtracting one month from Mar 31 → Feb 28/29).

`result` is the resulting UTC ISO 8601 timestamp formatted as
`YYYY-MM-DDTHH:MM:SSZ` (no fractional seconds).

## Compare semantics

- If BOTH durations are pure-time: reduce to total seconds and compare
  numerically. Output `"equal"`, `"less"` (a < b), or `"greater"`.
- If EITHER is calendar-bearing: output `"incomparable"`.

## Output schema

```json
{
  "results": [
    {"id": "op1", "kind": "add", "result": "2024-02-29T00:00:00Z"},
    {"id": "op2", "kind": "subtract", "result": "2024-04-01T10:30:00Z"},
    {"id": "op3", "kind": "compare", "result": "equal"}
  ],
  "errors": [],
  "valid": true
}
```

`results` is in the same order as `operations`. If an operation errors
(invalid duration, invalid anchor, unknown op), it does NOT appear in
`results`; instead a corresponding entry appears in `errors` with
`{"id": "...", "kind": "...", "detail": "..."}`. Error kinds:

- `invalid_duration` — duration string fails the grammar.
- `invalid_anchor` — anchor not in `YYYY-MM-DDTHH:MM:SSZ` form.
- `unknown_op` — op string not in `{add, subtract, compare}`.

`valid` is `true` iff `errors` is empty.
