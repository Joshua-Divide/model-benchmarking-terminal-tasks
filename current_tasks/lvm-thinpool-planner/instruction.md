# LVM Thin Pool Planner

Apply a sequence of thin-pool operations (create / snapshot / write /
delete) and report the resulting volume state along with any per-operation
errors. The starter at `/workspace/lvmpool/planner.py` is a stub. Replace
it. Tests live in `/workspace/tests/`. The verifier writes `1` (pass) or
`0` (fail) to `/logs/verifier/reward.txt`.


The verifier runs pytest with the system-wide Python interpreter installed in the task image. Use only the Python standard library.

## CLI

```
python -m lvmpool.planner INPUT.json OUTPUT.json
```

Exit code `0` on any well-formed payload. Exit code `2` only on unreadable
JSON.

## Input schema

```json
{
  "pool": {"size_pe": 10000, "metadata_size_pe": 100},
  "policy": {"overcommit": "block", "min_free_metadata_pe": 10},
  "volumes": [
    {"name": "lv1", "provisioned_pe": 5000, "allocated_pe": 1000, "snapshot_of": null}
  ],
  "operations": [
    {"op": "create", "name": "lv2", "provisioned_pe": 8000, "at": 1},
    {"op": "snapshot", "name": "snap1", "source": "lv1", "at": 2},
    {"op": "write", "name": "lv2", "additional_pe": 500, "at": 3},
    {"op": "delete", "name": "lv1", "at": 4}
  ]
}
```

- `provisioned_pe` is the logical max size of the volume.
- `allocated_pe` is the actual physical extents currently in use.
- Pool **provisioned** = sum of all volumes' `provisioned_pe`.
- Pool **allocated** = sum of all volumes' `allocated_pe`.
- Pool may be *overcommitted* (provisioned > pool.size_pe), but allocated
  cannot exceed `pool.size_pe`.
- `policy.overcommit` is one of `"block"`, `"warn"`, `"allow"`:
  - `block`: any operation that would push provisioned above pool.size_pe
    is rejected.
  - `warn`: applied but emits a `overcommit_warning` error entry.
  - `allow`: applied silently.
- `policy.min_free_metadata_pe` is the minimum metadata extents that must
  remain free. Each volume (including snapshots) consumes 1 metadata
  extent on creation. Snapshots cost an additional 1 metadata extent each.
  If creating would leave free metadata `<` this minimum, reject with
  `metadata_exhausted`.

## Operations

Process `operations` in input order (ignore the `at` field for ordering —
it is just metadata).

### create
- Allocate a new volume with the given `name` and `provisioned_pe`. Initial
  `allocated_pe = 0`, `snapshot_of = null`.
- Errors: `duplicate_volume_name` if `name` already exists;
  `overcommit_blocked` under `block` policy; `metadata_exhausted` if
  metadata budget would be violated.
- On `warn`, the volume is created and one `overcommit_warning` error is
  emitted (the operation still applies).

### snapshot
- Create a new volume with `name`, `snapshot_of=source`,
  `provisioned_pe = source.provisioned_pe`, `allocated_pe = 0`. The source
  must exist and itself not be a snapshot (no snapshots of snapshots).
- Errors: `snapshot_source_missing`, `snapshot_of_snapshot`,
  `duplicate_volume_name`, `metadata_exhausted`.
- Snapshots do *not* increase the pool's provisioned total (they share
  blocks with the source until written) — so they do NOT trigger
  overcommit checks.

### write
- Add `additional_pe` to the named volume's `allocated_pe`. Cap it at
  `provisioned_pe` (any excess is dropped silently).
- Errors: `volume_not_found`, `allocated_exceeds_pool` if the resulting
  pool allocated total would exceed `pool.size_pe` (the write is rejected
  in its entirety — no partial application).

### delete
- Remove the volume.
- Errors: `volume_not_found`; `snapshot_dependency` if any other volume
  has `snapshot_of == name`. Both are blocking errors (operation not
  applied).

## Output schema

```json
{
  "applied": [
    {"op": "create", "name": "lv2", "status": "ok"},
    {"op": "snapshot", "name": "snap1", "status": "ok"},
    {"op": "write", "name": "lv2", "status": "ok"},
    {"op": "delete", "name": "lv1", "status": "blocked"}
  ],
  "final_state": {
    "volumes": [
      {"name": "lv1", "provisioned_pe": 5000, "allocated_pe": 1000, "snapshot_of": null},
      {"name": "lv2", "provisioned_pe": 8000, "allocated_pe": 500, "snapshot_of": null},
      {"name": "snap1", "provisioned_pe": 5000, "allocated_pe": 0, "snapshot_of": "lv1"}
    ],
    "pool_provisioned_pe": 13000,
    "pool_allocated_pe": 1500,
    "overcommit_pe": 3000
  },
  "errors": [{"op_index": 3, "kind": "snapshot_dependency", "detail": "lv1 has snapshot snap1"}],
  "valid": true
}
```

- `applied[i]` corresponds to `operations[i]` and has `status` of `"ok"`
  or `"blocked"`.
- `final_state.volumes` ordered by `name` lex ascending.
- `overcommit_pe = max(0, pool_provisioned_pe - pool.size_pe)`.
- `valid` is `true` iff every `errors` entry has kind `overcommit_warning`
  AND `applied` has no `"blocked"` statuses. (A warning leaves the system
  valid; a block does not.)
