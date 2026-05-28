# Terraform Plan Sequencer

Order a set of pending Terraform-like resource operations into apply waves so
that every dependency is satisfied and replace cascades fire transitively.
The starter at `/workspace/tfseq/sequence.py` is a stub. Replace it. Tests
live in `/workspace/tests/`. The verifier writes `1` (pass) or `0` (fail) to
`/logs/verifier/reward.txt`.


The verifier runs pytest with the system-wide Python interpreter installed in the task image. Use only the Python standard library.

## CLI

```
python -m tfseq.sequence INPUT.json OUTPUT.json
```

Exit code `0` on any well-formed input; errors are reported in the payload.
Exit code `2` only on unreadable JSON.

## Input schema

```json
{
  "resources": [
    {
      "address": "aws_vpc.main",
      "action": "create",
      "depends_on": ["aws_iam_role.x"],
      "references": ["aws_iam_role.x"],
      "create_before_destroy": false,
      "triggers_replace": ["aws_lb.web"]
    }
  ]
}
```

- `action` is one of `"create"`, `"update"`, `"delete"`, `"replace"`, `"no-op"`.
- `depends_on` and `references` are both lists of addresses; they are unioned
  to form the dependency edge set.
- `create_before_destroy` only matters when the action ends up as `"replace"`.
- `triggers_replace` lists *other* resources whose action is forced up to
  `"replace"` when this resource itself becomes `"replace"`. Cascades are
  transitive and computed to a fixed point.

Addresses are unique strings; duplicates are reported as errors.

## Algorithm

1. **Validate input.**
   - Duplicate address → `duplicate_address` error.
   - A `depends_on`, `references`, or `triggers_replace` entry referring to
     an address not in `resources` → `unknown_dependency` error.
   - On any of those errors emit `steps: []` and bail out before sequencing.

2. **Cascade replaces.** Repeatedly: for every resource `r` whose current
   action is `"replace"`, set every address in `r.triggers_replace` to
   `"replace"` too (if not already). Stop when no changes. Resources newly
   upgraded to `"replace"` go into `cascaded_replaces` in input order.

3. **Decompose into operations.**
   - `create` → one op `create`.
   - `update` → one op `update`.
   - `delete` → one op `delete`.
   - `no-op` → no ops.
   - `replace` → two ops `create` (new) and `delete` (old). Their relative
     order within the plan is governed by `create_before_destroy`.

4. **Detect cycles in the dependency graph.** If a cycle exists in the union
   of `depends_on` and `references` edges (between non-no-op resources whose
   action produces ops), emit `cycle` error with `detail` set to one of the
   cycle's addresses (any, but deterministic — choose the lex-smallest
   address that appears in any detected cycle). Emit `steps: []`.

5. **Build the operation precedence graph.** For each operation `(addr, op)`:
   - A `create`/`update` op for `R` must run AFTER every `create`/`update`
     op of any address `R` depends on.
   - A `delete` op for `R` must run BEFORE the `delete` of any address `R`
     depends on. (Reverse direction for deletes.)
   - For a `replace` with `create_before_destroy=false`: `(R, delete)` must
     happen before `(R, create)`.
   - For a `replace` with `create_before_destroy=true`: `(R, create)` must
     happen before `(R, delete)`. Additionally, if some other `S` depends on
     `R` and is also being replaced or updated, `S`'s `create` must wait for
     `R`'s `create`.

6. **Wave scheduling.** Use Kahn's algorithm. At each round, take every op
   with zero remaining in-edges; group them into one step; remove them; emit
   them sorted within the step by `(address, op)` ascending (op order:
   `create` < `delete` < `update`).

7. **Filter `no-op` from output** — but they still count as nodes for the
   purpose of dependency resolution (an op depending on a no-op effectively
   has that dependency satisfied at wave 0).

## Output schema

```json
{
  "steps": [
    [{"address": "aws_iam_role.x", "op": "create"}],
    [{"address": "aws_vpc.main", "op": "create"}]
  ],
  "cascaded_replaces": ["aws_lb.web"],
  "errors": [{"kind": "cycle", "detail": "aws_a.b"}],
  "valid": true
}
```

- `valid` is `true` iff `errors` is empty.
- `steps` is `[]` when any fatal error (`cycle`, `duplicate_address`,
  `unknown_dependency`) is present.
- `cascaded_replaces` lists addresses upgraded to `replace` by transitive
  `triggers_replace`, in input order.
