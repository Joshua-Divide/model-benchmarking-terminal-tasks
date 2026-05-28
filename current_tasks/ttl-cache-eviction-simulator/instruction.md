# TTL Cache Eviction Simulator

Simulate a TTL- and LRU- aware byte-budgeted cache through a timeline of
operations. The starter at `/workspace/ttlcache/simulate.py` is a stub.
Replace it. Tests live in `/workspace/tests/`. The verifier writes `1`
(pass) or `0` (fail) to `/logs/verifier/reward.txt`.

## CLI

```
python -m ttlcache.simulate INPUT.json OUTPUT.json
```

Exit code `0` on any well-formed payload. Exit code `2` only on unreadable
JSON.

## Input schema

```json
{
  "cache": {"hard_limit_bytes": 1000, "soft_limit_bytes": 800},
  "events": [
    {"op": "put", "key": "k1", "size": 200, "ttl_ms": 5000, "at": 100},
    {"op": "get", "key": "k1", "at": 200},
    {"op": "tick", "at": 7000},
    {"op": "delete", "key": "k1", "at": 7500}
  ]
}
```

`soft_limit_bytes <= hard_limit_bytes`.

## Cache state

Each entry has: `{size, expires_at, last_access}`. `expires_at = at +
ttl_ms` at the moment of `put`. A `ttl_ms` of `0` means "no expiry" — but
for the output, encode `expires_at` as `null` in that case.

## Per-event semantics

Process `events` in input order. Within each op:

1. **Implicit expiry sweep first.** Before applying the op, evict any
   entry with `expires_at` set AND `expires_at <= event.at`. These count
   as `expirations`, not evictions. Add their keys to a per-op `expired`
   list (only on the op that triggered them — and for `tick`, that's
   exactly the op's job).

2. **Then apply the op:**

### put
- If `size > cache.hard_limit_bytes`, reject. Emit `oversized` error and
  set the op's `status` to `"rejected"`. Cache unchanged.
- Else if `key` exists: replace its `size`, `expires_at`, `last_access`.
- Else add the new entry.
- After the (re-)insert, if `total_bytes > cache.hard_limit_bytes`, evict
  least-recently-used entries (sorted by `last_access` ascending) one at
  a time until `total_bytes <= cache.soft_limit_bytes`. *Never* evict the
  entry we just put. List evicted keys in `evicted`. These count as
  `evictions`.
- `status` is `"ok"`.

### get
- If key not in cache (or just expired this tick): `status = "miss"`,
  increment `misses`.
- Else update `last_access = at` and set `status = "hit"`, increment
  `hits`.

### delete
- If key in cache: remove it; `status = "ok"`.
- Else `status = "missing"`. Not an error.

### tick
- Nothing more after the expiry sweep. `status = "ok"`.

## Output schema

```json
{
  "operations": [
    {"op": "put", "key": "k1", "at": 100, "status": "ok", "evicted": [], "expired": []},
    {"op": "get", "key": "k1", "at": 200, "status": "hit"},
    {"op": "tick", "at": 7000, "status": "ok", "expired": ["k1"]},
    {"op": "delete", "key": "k1", "at": 7500, "status": "missing"}
  ],
  "final_state": {
    "entries": [
      {"key": "k1", "size": 200, "expires_at": 5100, "last_access": 200}
    ],
    "total_bytes": 200
  },
  "stats": {"hits": 1, "misses": 0, "evictions": 0, "expirations": 1},
  "errors": [],
  "valid": true
}
```

- `operations` is one entry per input event, in input order. Each entry
  includes whichever of `evicted`/`expired`/`status`/`at`/`op`/`key` are
  relevant (omit `key` for `tick`).
- `final_state.entries` ordered by `key` lex ascending. `expires_at` is
  `null` when there is no expiry.
- `stats` is global across the run.
- `errors` is `oversized` only when a put was rejected for being larger
  than `hard_limit_bytes`. (Eviction is normal behavior, not an error.)

`valid` is `true` iff `errors` is empty.
