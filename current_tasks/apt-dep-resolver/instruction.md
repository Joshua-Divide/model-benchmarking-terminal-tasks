# APT Dependency Resolver

Resolve an APT-style install plan: pick versions of requested packages and
their dependencies subject to versioned depends, conflicts, and provides.
The starter at `/workspace/aptdep/resolve.py` is a stub. Replace it. Tests
live in `/workspace/tests/`. The verifier writes `1` (pass) or `0` (fail)
to `/logs/verifier/reward.txt`.


The verifier runs pytest with the system-wide Python interpreter installed in the task image. Use only the Python standard library.

## CLI

```
python -m aptdep.resolve INPUT.json OUTPUT.json
```

Exit code `0` on any well-formed payload. Exit code `2` only on unreadable
JSON.

## Input schema

```json
{
  "packages": [
    {
      "name": "libssl",
      "version": "1.1.1",
      "depends": [],
      "conflicts": [],
      "breaks": [],
      "provides": ["ssl-runtime"]
    },
    {
      "name": "libssl",
      "version": "3.0.5",
      "depends": [],
      "conflicts": ["libssl-legacy"],
      "breaks": [],
      "provides": ["ssl-runtime"]
    },
    {
      "name": "myapp",
      "version": "2.0",
      "depends": ["libssl (>= 3.0)"],
      "conflicts": [],
      "breaks": [],
      "provides": []
    }
  ],
  "installed": [],
  "request": [{"op": "install", "name": "myapp"}]
}
```

A constraint string is one of:

- `"name"` — any version satisfies.
- `"name (>= X)"`, `"name (<= X)"`, `"name (= X)"`, `"name (> X)"`,
  `"name (< X)"`, `"name (!= X)"`.

Version comparison: split the version on `.` into integer components and
compare lexicographically; missing trailing components are treated as `0`.
(E.g. `1.1` == `1.1.0`; `1.10` > `1.2`.)

`provides` declares virtual package names with no version. A constraint
against a virtual provider can only be a bare `"name"` (versioned
constraints on virtual providers always fail to match).

## Resolution algorithm

Treat the request as a single target set. Use backtracking:

1. Compile a candidate index: name → list of `(version, package)` pairs
   sorted by version DESCENDING (newest first).
2. For each `install` request, add `name` to the resolution queue.
3. Process the queue depth-first:
   - For each pending name, try its candidates in descending-version order.
   - For each candidate: check that adding it to the tentative plan
     doesn't violate any `conflicts` against already-selected packages
     (including virtual providers), and that no already-selected package
     `breaks` it.
   - Recurse on its `depends`: each depend must resolve to either an
     already-selected package, an installed package, or a fresh candidate.
   - If a candidate's recursion fails entirely, backtrack and try the next
     candidate of this name.
4. If no candidate works for the current target name → emit
   `unsatisfiable_dependency` error, plan is empty.

For an existing `installed` entry that satisfies the requested constraints,
do not include it in the plan (it stays installed). The plan is only the
*new* packages to install.

## Output schema

```json
{
  "plan": [
    {"name": "libssl", "version": "3.0.5"},
    {"name": "myapp", "version": "2.0"}
  ],
  "errors": [{"kind": "unsatisfiable_dependency", "detail": "myapp (>= 3.0) for myapp(install)"}],
  "valid": true
}
```

- `plan` ordered topologically by dependency: a package is listed AFTER
  every package it depends on. Within the same topological level, sort by
  name ascending.
- `valid` is `true` iff `errors` is empty.

## Error kinds

- `unsatisfiable_dependency`: a depended-on constraint has no candidate.
  Detail = `"<constraint> for <requester>"`.
- `package_not_found`: an `install` request names a package that isn't in
  the index. Detail = the name.
- `unknown_op`: a request `op` other than `install`. Skip the request.
