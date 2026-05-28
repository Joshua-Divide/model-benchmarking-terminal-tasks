<!-- harbor-task wasm-control-flow-stack-verifier -->
## Job

Replace the dummy implementation in `/workspace/wasmstack/verify.py` with a real WebAssembly control-flow stack verification engine.

Repair a stack verifier for typed bytecode with blocks, calls, and conditional branches. The CLI contract is:

```bash
python -m wasmstack.verify INPUT.json OUTPUT.json
```

The verifier runs pytest with the system-wide Python interpreter installed in the task image. Use only the Python standard library. Keep the implementation inside `/workspace/wasmstack/verify.py`.

## Input JSON

The top-level input is a JSON object. `instructions` is a list of stack-machine instructions. Supported ops are `const`, `drop`, `dup`, `swap`, `add`, `select`, `call`, `block`, `br_if`, and `end`.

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
- `summary` has integer `max_height`, `final_height`, and `error_count`.
- `items` is the final stack as `{"position": int, "type": str}` records from bottom to top.
- `errors` is a list of `{"code": str, "path": str, "detail": str}` records in deterministic discovery order.

## Required Behavior

- `const` pushes its `type`.
- `drop`, `dup`, and `swap` must detect stack underflow.
- `add` pops two values of its declared type and pushes that type.
- `select` pops an `i32` condition and two equal-typed values, then pushes that value type.
- `call` pops parameters in reverse order and pushes all result types.
- `block` records the current stack height and optional result type.
- `br_if` pops an `i32` condition and validates the referenced block depth and result type.
- `end` closes a block, trims temporaries, and preserves the block result if declared.
- Unclosed blocks and unknown operations are reported as errors.

## Determinism

- All output arrays must use the ordering stated above; do not rely on hash iteration order.
- All numeric summary values are integers.

## Exit

- Exit `0` for a parseable top-level JSON object after writing `OUTPUT.json`, even if `valid` is `false`.
- Exit `2` for the wrong argument count or unparseable/non-object input JSON. In those cases do not create the output JSON.
