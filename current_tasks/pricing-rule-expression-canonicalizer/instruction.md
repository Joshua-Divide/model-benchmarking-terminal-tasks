<!-- harbor-task pricing-rule-expression-canonicalizer -->
## Job

Replace the dummy implementation in `/workspace/pricingexpr/canonicalize.py` with a real Pricing rule expression canonicalization engine.

Repair a pricing expression canonicalizer with nested string and list operators. The CLI contract is:

```bash
python -m pricingexpr.canonicalize INPUT.json OUTPUT.json
```

The verifier runs pytest with the system-wide Python interpreter installed in the task image. Use only the Python standard library. Keep the implementation inside `/workspace/pricingexpr/canonicalize.py`.

## Input JSON

The top-level input is a JSON object. `context.vars` and `context.env` are string maps. `expressions` is a list of literal strings or nested `$<OP:...>` expressions.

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
- `summary` has integer `expanded_count`, `truthy_count`, and `error_count`.
- `items` has `{"index": int, "input": str, "value": str}` for each expression.
- `errors` is a list of `{"code": str, "path": str, "detail": str}` records in deterministic discovery order.

## Required Behavior

- Literals that are not wrapped in `$<...>` evaluate to themselves.
- `BOOL`, `NOT`, `AND`, `OR`, and `IF` use CMake-style false values: empty string, `0`, `FALSE`, `OFF`, and `NO` are false.
- `STREQUAL` compares two evaluated strings.
- `IN_LIST` checks membership in a semicolon-delimited list.
- `LOWER_CASE` lowercases its single evaluated argument.
- `JOIN` joins its evaluated arguments after the separator.
- `VAR` reads from `context.vars`; `ENV` reads from `context.env`; missing keys become empty strings.
- Arguments are split on commas only at the current expression nesting depth.
- Unknown operators or wrong arity emit `bad_expression` and evaluate to empty string.

## Determinism

- All output arrays must use the ordering stated above; do not rely on hash iteration order.
- All numeric summary values are integers.

## Exit

- Exit `0` for a parseable top-level JSON object after writing `OUTPUT.json`, even if `valid` is `false`.
- Exit `2` for the wrong argument count or unparseable/non-object input JSON. In those cases do not create the output JSON.
