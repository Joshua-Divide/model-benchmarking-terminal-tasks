<!-- harbor-task hospital-infusion-chair-scheduler -->
## Job

Replace the dummy implementation in `/workspace/infusionsched/schedule.py` with a real Hospital infusion chair scheduling engine.

Repair an infusion chair scheduler with chair capacity, dependencies, and due-time tardiness. The CLI contract is:

```bash
python -m infusionsched.schedule INPUT.json OUTPUT.json
```

The verifier runs pytest with the system-wide Python interpreter installed in the task image. Use only the Python standard library. Keep the implementation inside `/workspace/infusionsched/schedule.py`.

## Input JSON

The top-level input is a JSON object. `resources` contains `id` and `capacity`. `jobs` contains `id`, `duration`, `demand`, `depends`, `release`, `due`, and `priority`.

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
- `summary` has integer `scheduled_count`, `rejected_count`, `makespan`, and `tardy_count`.
- `items` contains scheduled jobs as `{"id": str, "start": int, "end": int}` sorted by start time then id.
- `errors` is a list of `{"code": str, "path": str, "detail": str}` records in deterministic discovery order.

## Required Behavior

- A job demanding more of any resource than capacity emits `demand_exceeds_capacity` and is rejected.
- A dependency on an unknown job emits `missing_dependency` and rejects that job.
- A job is available only after its release time and after every dependency has completed.
- At a scheduling time, available jobs are considered by descending priority, then earliest due time, then id.
- A job starts only if all resource demands fit beside currently running jobs.
- Jobs are non-preemptive and end at `start + duration`.
- When no more jobs can start at the current time, time advances to the next completion or release.
- Unresolvable dependency cycles emit `dependency_cycle` for remaining jobs.
- `tardy_count` counts scheduled jobs whose end is greater than `due`.

## Determinism

- All output arrays must use the ordering stated above; do not rely on hash iteration order.
- All numeric summary values are integers.

## Exit

- Exit `0` for a parseable top-level JSON object after writing `OUTPUT.json`, even if `valid` is `false`.
- Exit `2` for the wrong argument count or unparseable/non-object input JSON. In those cases do not create the output JSON.
