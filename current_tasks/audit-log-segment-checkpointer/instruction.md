<!-- harbor-task audit-log-segment-checkpointer -->
## Job

Replace the dummy implementation in `/workspace/auditsegment/checkpoint.py` with a real Append-only audit segment checkpointing engine.

Repair an audit-segment checkpointer that handles stale checkpoints and conflicting segment terms. The CLI contract is:

```bash
python -m auditsegment.checkpoint INPUT.json OUTPUT.json
```

The verifier runs pytest with the system-wide Python interpreter installed in the task image. Use only the Python standard library. Keep the implementation inside `/workspace/auditsegment/checkpoint.py`.

## Input JSON

The top-level input is a JSON object. `snapshot` has `last_index` and `last_term`. `log` contains existing entries with `index`, `term`, and `command`. `appends` is a sequence of leader append records with `prev_index`, `prev_term`, `entries`, and `leader_commit`.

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
- `summary` has integer `last_index`, `last_term`, `commit_index`, and `log_length`.
- `items` is the post-snapshot log, sorted by index; each entry is `{"index": int, "term": int, "command": str}`.
- `errors` is a list of `{"code": str, "path": str, "detail": str}` records in deterministic discovery order.

## Required Behavior

- Existing log entries at or before the snapshot index are discarded.
- The remaining log should be contiguous after the snapshot; gaps emit `log_gap`.
- An append is rejected with `prev_mismatch` unless its previous index and term match the snapshot or current log.
- Conflicting entries at the same index but different term truncate that entry and every following entry before appending.
- Entries already present with the same index and term are idempotent.
- A new entry whose index is not exactly one after the current last index emits `entry_gap`.
- The commit index advances to `min(leader_commit, last_index)` and never moves backward.
- Output order is deterministic by log index.

## Determinism

- All output arrays must use the ordering stated above; do not rely on hash iteration order.
- All numeric summary values are integers.

## Exit

- Exit `0` for a parseable top-level JSON object after writing `OUTPUT.json`, even if `valid` is `false`.
- Exit `2` for the wrong argument count or unparseable/non-object input JSON. In those cases do not create the output JSON.
