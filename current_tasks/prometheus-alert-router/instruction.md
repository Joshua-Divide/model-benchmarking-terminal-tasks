# Prometheus Alert Router

Route a batch of alerts through an Alertmanager-style routing tree with
inhibition rules. The starter at `/workspace/alertroute/router.py` is a stub.
Replace it. Tests live in `/workspace/tests/`. The verifier writes `1`
(pass) or `0` (fail) to `/logs/verifier/reward.txt`.


The verifier runs pytest with the system-wide Python interpreter installed in the task image. Use only the Python standard library.

## CLI

```
python -m alertroute.router INPUT.json OUTPUT.json
```

Exit code `0` on any well-formed payload; errors are reported in the output.
Exit code `2` only on unreadable JSON.

## Input schema

```json
{
  "tree": {
    "receiver": "default",
    "matchers": {},
    "group_by": ["alertname"],
    "continue": false,
    "routes": [
      {
        "receiver": "team-a",
        "matchers": {"service": "api"},
        "group_by": ["service"],
        "continue": false,
        "routes": []
      }
    ]
  },
  "inhibit_rules": [
    {
      "source_matchers": {"severity": "critical"},
      "target_matchers": {"severity": "warning"},
      "equal": ["alertname"]
    }
  ],
  "alerts": [
    {"id": "a1", "labels": {"alertname": "HighLatency", "service": "api", "severity": "warning"}}
  ]
}
```

- `matchers` is an exact-match map (label = value) — all entries must match
  for the route to match.
- `group_by` is the list of label names whose values form the group key. If
  a route omits `group_by`, it inherits the parent's `group_by`.
- `continue` (default `false`) controls sibling traversal — see below.

## Routing algorithm

The root route matches every alert (no matchers). For every alert:

1. Start at the root. If the alert's labels do not satisfy the root's
   matchers (impossible for the root in practice, since its matchers are
   empty), it is unrouted.
2. At the current route, iterate its children in the order they appear in
   `routes`. For each child that matches the alert's labels:
   - **Descend** into that child recursively (treating it as the new current
     route).
   - The recursion returns a list of `(receiver, group_by)` pairs the alert
     is assigned to (always non-empty).
   - If the child's `continue` is `false`, stop iterating siblings at this
     level.
   - If the child's `continue` is `true`, continue trying later siblings.
3. If no child matched, the alert is assigned to *this* route's receiver
   with this route's effective `group_by` (the route's own `group_by`, or
   inherited from parent if absent).

The result is a list of `(receiver, group_by, alert)` triples. Group alerts
by `(receiver, group_key)` where `group_key` is the string formed from
sorted `label=value` pairs of the alert restricted to the effective
`group_by`, joined by `|`.

## Inhibition

After routing, an alert `A` is **inhibited** if there exists *another* alert
`S` such that:

- `S` matches all `source_matchers` of some inhibit rule.
- `A` matches all `target_matchers` of that same rule.
- For every label in `equal`, both `A` and `S` have the same value (and both
  have that label).
- `A != S`.

Inhibited alerts are removed from their routed groups but are listed in
`inhibited` (by id, in input order).

## Output schema

```json
{
  "routed": [
    {
      "receiver": "team-a",
      "group_key": "service=api",
      "group_by": ["service"],
      "alerts": ["a1"]
    }
  ],
  "inhibited": ["a3"],
  "errors": [{"kind": "unknown_label_in_group_by", "detail": "..."}],
  "valid": true
}
```

Determinism:

- `routed` ordered by `(receiver, group_key)` lex ascending.
- `alerts` within a group ordered by alert id ascending.
- `inhibited` is in input order.

`valid` is `true` iff `errors` is empty. Errors:

- `unknown_label_in_group_by`: an alert's effective group_by contains a label
  the alert does not have. The alert is still routed but its group_key uses
  the literal value `"<missing>"` for the missing label.
