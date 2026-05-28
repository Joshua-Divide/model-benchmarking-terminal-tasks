# Rsync Update Planner

Plan the file operations rsync would perform between a source tree and a
destination tree, with optional `--link-dest` parallel trees and a handful of
behavior-shaping flags. The starter at `/workspace/rsyncplan/planner.py` is
a stub. Replace it. Tests live in `/workspace/tests/`. The verifier writes
`1` (pass) or `0` (fail) to `/logs/verifier/reward.txt`.


The verifier runs pytest with the system-wide Python interpreter installed in the task image. Use only the Python standard library.

## CLI

```
python -m rsyncplan.planner INPUT.json OUTPUT.json
```

Exit code `0` on any well-formed payload; errors are reported in the output
payload. Exit code `2` only on unreadable JSON.

## Input schema

```json
{
  "source_tree": [
    {"path": "a/b.txt", "mtime": 100, "size": 50, "checksum": "abc123"}
  ],
  "dest_tree": [
    {"path": "a/b.txt", "mtime": 90, "size": 50, "checksum": "abc123"}
  ],
  "link_dest_trees": [
    [{"path": "a/b.txt", "mtime": 90, "size": 50, "checksum": "abc123"}]
  ],
  "options": {
    "checksum": false,
    "size_only": false,
    "delete": false,
    "inplace": false
  }
}
```

Every file has a unique `path` within its own tree. `link_dest_trees` is a
list-of-lists: zero or more parallel reference trees, numbered `0..N-1`.

## Decision rules per path

For each source path, decide the op:

1. **Quick check** (rsync default, `checksum: false` and `size_only: false`):
   identical iff `size` equal AND `mtime` equal.
2. **size_only**: identical iff `size` equal (mtime ignored).
3. **checksum**: identical iff `checksum` equal (mtime and size ignored).

`size_only` and `checksum` are mutually exclusive — if both are `true`,
emit a `conflicting_options` error and bail out with `operations: []`.

For each source path `p`:

- If `p` exists in `dest_tree` and the comparison rule says "identical":
  emit `{"path": p, "op": "skip", "source": "primary"}`.
- Else if `p` exists in `dest_tree` (but not identical):
  emit `{"path": p, "op": "transfer", "source": "primary"}`.
- Else if `p` does NOT exist in `dest_tree`:
  - Check each `link_dest_trees[i]` in order. If any entry for `p` in
    `link_dest_trees[i]` is "identical to the source `p`" by the same rule
    above, emit `{"path": p, "op": "hardlink", "source": f"linkdest-{i}"}`
    and stop.
  - Otherwise emit `{"path": p, "op": "transfer", "source": "primary"}`.

For paths in `dest_tree` but NOT in `source_tree`:

- If `options.delete` is `true`: emit
  `{"path": p, "op": "delete", "source": "primary"}`.
- If `options.delete` is `false`: emit nothing.

### `inplace`

If `options.inplace` is `true`, every `transfer` op gets a key
`"inplace": true`. Otherwise the key is absent (or `false`). This does NOT
change which paths get `transfer` vs `skip` — only the decoration.

## Output schema

```json
{
  "operations": [
    {"path": "a/b.txt", "op": "transfer", "source": "primary"},
    {"path": "c/d.bin", "op": "hardlink", "source": "linkdest-0"}
  ],
  "stats": {
    "transfer": 1, "skip": 0, "hardlink": 1, "delete": 0,
    "total_bytes_transferred": 50
  },
  "errors": [],
  "valid": true
}
```

- `total_bytes_transferred` sums `size` over `transfer` ops only.
- `operations` ordered by `path` lex ascending.

## Errors

- `duplicate_path`: same path appears twice in `source_tree` or `dest_tree`
  or any single `link_dest_trees[i]`. Emit one error per duplicate.
- `conflicting_options`: both `checksum` and `size_only` are `true`.
  `operations: []`, `stats` all zero, `valid: false`.

`valid` is `true` iff `errors` is empty.
