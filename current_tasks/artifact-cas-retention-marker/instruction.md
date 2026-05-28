<!-- harbor-task artifact-cas-retention-marker -->
## Job

Replace the dummy implementation in `/workspace/casretain/mark.py` with a real Artifact CAS retention proofing engine.

Repair a CAS retention marker that must verify protected artifact proofs and detect missing ranges. The CLI contract is:

```bash
python -m casretain.mark INPUT.json OUTPUT.json
```

The verifier runs pytest with the system-wide Python interpreter installed in the task image. Use only the Python standard library. Keep the implementation inside `/workspace/casretain/mark.py`.

## Input JSON

The top-level input is a JSON object. `leaves` contains `index` and `data`. `proofs` contains `target`, `siblings` (`side` is `left` or `right`, `hash` is hex text), and expected `root`. `range` is inclusive `[start, end]` for required leaf coverage.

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
- `summary` has integer `verified_count`, `failed_count`, `gap_count`, and `leaf_count`.
- `items` contains one record per proof sorted by target: `{"target": int, "verified": bool, "root": str}`.
- `errors` is a list of `{"code": str, "path": str, "detail": str}` records in deterministic discovery order.

## Required Behavior

- Leaf hashes are SHA-256 of `L:<index>:<data>`.
- Parent hashes are SHA-256 of `N:<left_hash>:<right_hash>`.
- Sibling order is applied exactly as listed from leaf toward root.
- A missing target leaf emits `missing_leaf` and the proof fails.
- A sibling side other than `left` or `right` emits `bad_sibling_side`.
- A computed root different from the declared root emits `root_mismatch`.
- Every integer in the inclusive requested range must be present as a leaf or `range_gap` is emitted.
- Proof items are sorted by target regardless of input order.

## Determinism

- All output arrays must use the ordering stated above; do not rely on hash iteration order.
- All numeric summary values are integers.

## Exit

- Exit `0` for a parseable top-level JSON object after writing `OUTPUT.json`, even if `valid` is `false`.
- Exit `2` for the wrong argument count or unparseable/non-object input JSON. In those cases do not create the output JSON.
