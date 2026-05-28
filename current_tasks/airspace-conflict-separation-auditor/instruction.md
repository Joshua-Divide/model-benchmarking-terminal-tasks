<!-- harbor-task airspace-conflict-separation-auditor -->
## Job

Replace the dummy implementation in `/workspace/airspaceaudit/audit.py` with a real Airspace separation coverage auditing engine.

Repair an airspace separation auditor that resolves overlapping protected intervals. The CLI contract is:

```bash
python -m airspaceaudit.audit INPUT.json OUTPUT.json
```

The verifier runs pytest with the system-wide Python interpreter installed in the task image. Use only the Python standard library. Keep the implementation inside `/workspace/airspaceaudit/audit.py`.

## Input JSON

The top-level input is a JSON object. `limits` is a half-open integer universe `[start, end]`. `rules` contains `id`, half-open `range`, integer `priority`, and `action`.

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
- `summary` has integer `covered_length`, `gap_count`, `shadowed_count`, and `segment_count`.
- `items` is the deterministic partition as `{"start": int, "end": int, "action": str, "rule_id": str|null}`.
- `errors` is a list of `{"code": str, "path": str, "detail": str}` records in deterministic discovery order.

## Required Behavior

- Rules outside the universe or with empty/reversed ranges emit `bad_range`.
- The partition uses every rule start/end plus the universe endpoints.
- For each segment, the highest priority active rule wins.
- Priority ties are resolved by earlier input order.
- Adjacent winning segments with the same action and rule id are merged.
- Segments with no active rule are emitted as `gap` with `rule_id: null`.
- A normalized rule that wins no segment emits `shadowed_rule`.
- Covered length excludes gaps.

## Determinism

- All output arrays must use the ordering stated above; do not rely on hash iteration order.
- All numeric summary values are integers.

## Exit

- Exit `0` for a parseable top-level JSON object after writing `OUTPUT.json`, even if `valid` is `false`.
- Exit `2` for the wrong argument count or unparseable/non-object input JSON. In those cases do not create the output JSON.
