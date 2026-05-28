# Rego-Subset Policy Evaluator

Evaluate a constrained Rego-like policy DSL over an `input` document and an
optional `data` document. The starter at `/workspace/regopol/eval.py` is a
stub. Replace it. Tests live in `/workspace/tests/`. The verifier writes
`1` (pass) or `0` (fail) to `/logs/verifier/reward.txt`.


The verifier runs pytest with the system-wide Python interpreter installed in the task image. Use only the Python standard library.

## CLI

```
python -m regopol.eval INPUT.json OUTPUT.json
```

Exit code `0` on any well-formed payload. Exit code `2` only on unreadable
JSON.

## Input schema

```json
{
  "data": {"users": {"alice": {"role": "admin"}}},
  "input": {"action": "delete", "user_id": "alice"},
  "rules": [
    {
      "name": "deny",
      "kind": "boolean",
      "default": false,
      "body": [
        {"op": "equals", "lhs_path": "input.action", "rhs_literal": "delete"},
        {"op": "equals", "lhs_path": "data.users.alice.role", "rhs_literal": "admin"}
      ]
    },
    {
      "name": "deny_reasons",
      "kind": "partial_set",
      "value_path": "input.user_id",
      "body": [
        {"op": "equals", "lhs_path": "input.action", "rhs_literal": "delete"}
      ]
    }
  ]
}
```

`kind` is one of `"boolean"` or `"partial_set"`.

## Path resolution

A path is a dot-joined sequence rooted at either `input.` or `data.`.
Resolution walks each segment as a dict key. If any segment is missing, the
path is *undefined*. Referencing an undefined path inside a body condition
evaluates that condition to `false`. (Different from Rego "undefined", but
simpler.)

## Operators

- `{"op": "equals", "lhs_path": ..., "rhs_literal": ...}` — true iff
  `lhs_path` resolves and equals `rhs_literal` by Python `==`.
- `{"op": "not_equals", "lhs_path": ..., "rhs_literal": ...}` — true iff
  `lhs_path` resolves and does not equal `rhs_literal`.
- `{"op": "exists", "path": ...}` — true iff the path resolves.
- `{"op": "missing", "path": ...}` — true iff the path does not resolve.
- `{"op": "in_set", "value_path": ..., "set_literal": [...]}` — true iff
  `value_path` resolves and the value is in `set_literal`.
- `{"op": "greater_than", "lhs_path": ..., "rhs_literal": <number>}` —
  true iff `lhs_path` resolves to a number greater than `rhs_literal`.
- `{"op": "regex_match", "path": ..., "pattern": ...}` — true iff `path`
  resolves to a string matching the Python `re.search` of `pattern`.
- Any other `op` value → `invalid_op` error and that condition evaluates
  `false`.

A rule **fires** iff every condition in its `body` evaluates `true`.
An empty `body` is treated as `true` (the rule always fires).

## Composition

Multiple rules may share a `name`.

- For `boolean` rules with the same name: `evaluations[name]` is `true` if
  *any* rule fires; otherwise the `default` value of the first such rule in
  input order (or `false` if none provide a default).
- For `partial_set` rules: `evaluations[name]` is the sorted, deduplicated
  list of values obtained by resolving the `value_path` of every firing
  rule. Default value (if no rule fires) is `[]`.

A `name` collision between a `boolean` rule and a `partial_set` rule is an
error (`kind_collision`), and that name is omitted from `evaluations`.

## Output schema

```json
{
  "evaluations": {"deny": true, "deny_reasons": ["alice"]},
  "errors": [{"kind": "invalid_op", "detail": "..."}],
  "valid": true
}
```

`evaluations` is a dict keyed by rule name (no required ordering; tests use
membership). `errors` is in input order over the rule scan. `valid` is
`true` iff `errors` is empty.
