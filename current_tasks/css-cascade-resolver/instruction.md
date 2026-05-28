# CSS Cascade Resolver

You are given a deliberately incomplete Python module that should resolve the
winning CSS declaration per (element, property) under a constrained cascade
model. The current implementation is a stub. Replace it with a correct one.

Source lives at `/workspace/csscascade/resolve.py`. Tests in
`/workspace/tests/` exercise the contract below and are not visible during
solving. The verifier writes `1` (pass) or `0` (fail) to
`/logs/verifier/reward.txt`.


The verifier runs pytest with the system-wide Python interpreter installed in the task image. Use only the Python standard library.

## CLI

```
python -m csscascade.resolve INPUT.json OUTPUT.json
```

Exit code `0` for any well-formed input (errors are reported in the output
payload, not as a non-zero exit). Exit code `2` only when the JSON itself is
unreadable or the top-level shape is wrong (e.g. missing `layers`).

## Input schema

```json
{
  "layers": ["base", "components", "utilities"],
  "rules": [
    {
      "id": "r17",
      "layer": "components",
      "selector": {"tag": "button", "classes": ["primary"], "id": null, "where": false},
      "declarations": [{"property": "color", "value": "red", "important": false}],
      "source_order": 14
    }
  ],
  "elements": [
    {"id": "e1", "tag": "button", "classes": ["primary", "lg"], "element_id": null}
  ],
  "query": ["color", "background"]
}
```

Notes:

- `layers` is an ordered list. Earlier index = lower layer. A rule whose
  `layer` is `null` is **unlayered**.
- Each rule's `id` and `source_order` are unique across the input. Source
  order is an integer; larger = later in stylesheet text.
- `selector.tag` may be `"*"` meaning "match any tag".
- `selector.where == true` simulates the CSS `:where()` pseudo-class: the
  entire selector contributes zero specificity even if it has id/classes.
- `selector.id` (when not `null`) must equal `element.element_id` for a match.
  An empty `selector.classes` array matches any element's classes.
- `query` is the list of properties to resolve per element, in that order.

## Cascade rules (apply in this exact precedence)

For each (element, property) the winning declaration is chosen by:

1. **Selector match.** Tag must equal `selector.tag` (or `selector.tag == "*"`).
   Every class in `selector.classes` must be present in the element's classes.
   If `selector.id` is non-null, it must equal `element.element_id`.

2. **Importance / layer interaction.**
   - For declarations where `important == false` (normal):
     - A *layered* declaration always beats an *unlayered* one.
     - Among layered, later layer (higher index in `layers`) wins over earlier.
   - For declarations where `important == true` (important):
     - The order of layers is **reversed**: earlier layer wins over later.
     - An *unlayered* important declaration beats every layered important
       declaration.
   - **Any** important declaration beats every normal declaration regardless
     of layer.

3. **Specificity.** Compute `(a, b, c)` where `a = 1 if selector.id else 0`,
   `b = len(selector.classes)`, `c = 0 if selector.tag in (null, "*") else 1`.
   If `selector.where` is true, the entire tuple is `(0, 0, 0)`. Higher tuple
   compared lexicographically wins.

4. **Source order.** On a full tie, the rule with the larger `source_order`
   wins.

If no rule applies for a (element, property), record it in `unresolved`. This
is not an error.

## Output schema

```json
{
  "resolved": [
    {
      "element": "e1",
      "property": "color",
      "winner_rule": "r17",
      "value": "red",
      "important": false,
      "specificity": [0, 1, 1],
      "layer": "components"
    }
  ],
  "unresolved": [{"element": "e2", "property": "background", "reason": "no_match"}],
  "errors": [{"kind": "...", "detail": "..."}],
  "valid": true
}
```

Ordering: emit `resolved` entries by element-input-order outer, then by
`query` order inner. Skip-and-record-in-`unresolved` when no rule matches.
`layer` in a resolved entry is the rule's layer string (or `null` if the
winning rule is unlayered).

## Error kinds

- `unknown_layer_in_rule`: a rule references a layer not in `layers`. Exclude
  that rule from cascade computation; emit one error per offending rule.
- `duplicate_source_order`: two rules share a `source_order`. Emit one error
  per duplicate pair; both rules still participate (deterministic break by
  `id` ascending after source-order tie).
- `duplicate_rule_id`: two rules share an `id`. Emit error; later rule in
  input order wins on conflict.

`valid` is `true` iff `errors` is empty.

## Determinism

Two runs over the same input must produce byte-identical output. Use stable
sorts and stable iteration; do not iterate over Python sets when the order
affects output.
