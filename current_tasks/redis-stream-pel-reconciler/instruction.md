# Redis Stream PEL Reconciler

Replay a log of Redis Streams operations (`XADD`, `XREADGROUP`, `XACK`,
`XCLAIM`, `XAUTOCLAIM`) and produce the resulting Pending Entries List
(PEL) per consumer group. The starter at `/workspace/redispel/replay.py`
is a stub. Replace it. Tests live in `/workspace/tests/`. The verifier
writes `1` (pass) or `0` (fail) to `/logs/verifier/reward.txt`.


The verifier runs pytest with the system-wide Python interpreter installed in the task image. Use only the Python standard library.

## CLI

```
python -m redispel.replay INPUT.json OUTPUT.json
```

Exit code `0` on any well-formed payload. Exit code `2` only on unreadable
JSON.

## Input schema

```json
{
  "groups": ["g1"],
  "events": [
    {"op": "XADD",        "id": "1-0", "fields": {"key": "value"}},
    {"op": "XREADGROUP",  "group": "g1", "consumer": "c1", "ids": ["1-0"], "at": 100},
    {"op": "XACK",        "group": "g1", "ids": ["1-0"]},
    {"op": "XCLAIM",      "group": "g1", "consumer": "c2", "ids": ["1-0"], "min_idle_ms": 5000, "at": 6000},
    {"op": "XAUTOCLAIM",  "group": "g1", "consumer": "c2", "min_idle_ms": 5000, "at": 7000, "count": 10}
  ]
}
```

Stream entries are identified by string ids like `"1-0"` (Redis-format
millis-seq). Order in `events` is the replay order.

## Operation semantics

State per group `g`:

- `pending[g]` is a dict from entry-id → `{consumer, delivery_count,
  last_delivered_ms}`.

Process each event in order:

### XADD
Adds the entry to the *stream* (separate set of known ids). No PEL change.

### XREADGROUP
For each id in `ids`:
- If the id is not in the stream → `unknown_id`.
- If the id is already in `pending[group]` and the owner is the same
  consumer → bump `delivery_count` by 1, set `last_delivered_ms = at`.
- If already pending under a different consumer → `entry_already_owned`.
- Otherwise, add to PEL with `consumer = consumer`, `delivery_count = 1`,
  `last_delivered_ms = at`.

### XACK
For each id in `ids`:
- If not in `pending[group]` → `ack_not_pending`.
- Else remove it from `pending[group]`.

### XCLAIM
For each id in `ids`:
- If not in `pending[group]` → `claim_not_pending`.
- Else compute idle: `at - last_delivered_ms`.
- If `idle < min_idle_ms` → `claim_min_idle_unmet`.
- Else reassign: set consumer = `consumer`, increment `delivery_count` by
  1, set `last_delivered_ms = at`.

### XAUTOCLAIM
Scan `pending[group]` in id-ascending order. For up to `count` entries
whose `idle = at - last_delivered_ms >= min_idle_ms`, reassign them to
`consumer`. Increment `delivery_count`, set `last_delivered_ms = at`. The
remainder is untouched. (No errors emitted by XAUTOCLAIM for missing
ids — it simply scans what is present.)

### Unknown group
Any `group` in an op that isn't in `groups`: emit `unknown_group` and skip
the op.

## Output schema

```json
{
  "stream_ids": ["1-0", "2-0"],
  "pending_per_group": {
    "g1": [
      {"id": "1-0", "consumer": "c2", "delivery_count": 3, "last_delivered_ms": 7000}
    ]
  },
  "errors": [{"op_index": 4, "kind": "claim_min_idle_unmet", "detail": "idle=3000<5000"}],
  "valid": true
}
```

- `stream_ids` is the union of all `XADD` ids, sorted by (millis, seq).
- `pending_per_group[g]` is sorted by `id` (millis ascending, then seq
  ascending).
- `errors` carry `op_index` (0-based index into `events`) so a tester can
  attribute them.

`valid` is `true` iff `errors` is empty.

Sorting ids: split on `-` once, parse both halves as ints, sort by
`(millis, seq)` ascending.
