<!-- harbor-task bgp-route-leak-auditor -->
## Task

The route-leak auditor at `/workspace/bgpaudit/audit.py` is a placeholder. It currently returns canned output instead of analysing the supplied BGP RIB. Replace it with a real Gao–Rexford valley-free auditor.

The CLI must remain:

```bash
python -m bgpaudit.audit INPUT.json OUTPUT.json
```

The validator will run the auditor using the system-wide Python interpreter installed in the container. No third-party dependencies. Keep the implementation inside `/workspace/bgpaudit/audit.py`. Do not change the JSON field names.

## Input JSON

```json
{
  "as_relationships": [
    {"provider": "AS100", "customer": "AS200"},
    {"peer_a": "AS300", "peer_b": "AS400"}
  ],
  "announcements": [
    {
      "id": "ann-1",
      "prefix": "10.0.0.0/24",
      "origin": "AS999",
      "as_path": ["AS999", "AS500", "AS200", "AS100"]
    }
  ]
}
```

Relationship objects are one of:

- **Provider-to-customer**: object with exactly the keys `provider` and `customer`. The provider AS sells transit to the customer AS. Asymmetric.
- **Peer**: object with exactly the keys `peer_a` and `peer_b`. The two peers exchange only customer routes. Symmetric.

There is at most one declared relationship between any unordered pair of ASes. Treat AS identifiers as opaque uppercase strings (do not parse the numeric part).

`as_path` is the path the announcement traversed, **origin first** (index `0`) and the **receiving neighbour last**. The receiving neighbour exported this prefix to the auditor's observation point. Each consecutive pair `(as_path[i], as_path[i+1])` is classified using the declared relationships, **from the perspective of `as_path[i]` exporting to `as_path[i+1]`**:

- `up` — `as_path[i]` is a customer of `as_path[i+1]`. The route is climbing toward a provider.
- `down` — `as_path[i]` is a provider of `as_path[i+1]`. The route is being delivered to a customer.
- `peer` — the pair has a declared peer relationship.
- `unknown` — no declared relationship between the two ASes.

`origin` must equal `as_path[0]`. If it does not, classify the announcement as a `bad_origin` violation (see below).

## Output JSON

Generate exactly one JSON object with these top-level keys, in this set:

```json
{
  "valid": [
    {"id": "...", "prefix": "...", "as_path": ["AS...", "..."], "pattern": "up*peer?down*"}
  ],
  "violations": [
    {"id": "...", "kind": "...", "hop_index": 0, "detail": "..."}
  ],
  "summary": {
    "announcement_count": 0,
    "valid_count": 0,
    "violation_count": 0,
    "violations_by_kind": {"valley": 0, "as_loop": 0, "bad_origin": 0, "unknown_link": 0}
  }
}
```

`valid[*].pattern` is the literal string `"up*peer?down*"` for every accepted announcement. It is included so consumers can confirm the auditor enforced the Gao–Rexford shape.

`violations[*].kind` is one of the four strings listed in `violations_by_kind`. `hop_index` identifies the AS path index at which the violation was first detected, using these rules:

- `bad_origin` — `hop_index` is `0`. `detail` is `"origin_mismatch"`. Detected when `origin != as_path[0]` (including when `as_path` is empty).
- `as_loop` — first index `i` such that `as_path[i]` appears earlier in `as_path`. `detail` is the repeated AS identifier.
- `unknown_link` — first index `i` where the edge `(as_path[i], as_path[i+1])` is `unknown`. `detail` is the literal string `"AS_X->AS_Y"` using the two AS identifiers.
- `valley` — first edge index `i` where the classification breaks the `up* peer? down*` state machine. `detail` is one of `"down_then_up"`, `"down_then_peer"`, `"peer_then_up"`, `"peer_then_peer"`. (The two pre-`peer` strings refer to: previous edge classification → current edge classification.)

An announcement produces **at most one** entry in `violations`. The first violation encountered, evaluated in the priority order below, is the one reported. An announcement is `valid` only if it has zero violations.

## Detection priority (apply in order, stop at first hit)

1. `bad_origin` — checked first; uses the announcement as a whole.
2. `as_loop` — scan `as_path` left-to-right.
3. `unknown_link` — scan edges left-to-right.
4. `valley` — apply the regular expression `up* peer? down*` as a state machine over the edge sequence; report the first edge that violates it.

A path with a single AS (length 1) has zero edges and is valid as long as the `bad_origin` check passes.

## AS-path semantics

- Two ASes with **no declared relationship** produce an `unknown` edge; this is itself a violation. Do not infer relationships.
- A relationship declared in both directions (e.g. `{provider:A, customer:B}` and `{provider:B, customer:A}`) is itself ill-formed input — the auditor must raise an error and exit with status `2`. The same applies when the same unordered pair appears twice under any mix of provider/customer and peer relationships, or when an AS is given as its own provider/customer/peer.
- Peer relationships are symmetric. Provider/customer is directed.
- AS identifiers in `as_path` are compared as exact strings.

## Determinism

- `valid` follows the order of the input `announcements` list.
- `violations` follows the order of the input `announcements` list. A skipped announcement (because of a violation) is omitted from `valid`.
- `summary.violations_by_kind` always contains the four fixed keys above (zero counts are kept).

## CLI contract

- The program reads JSON from `argv[1]`, writes JSON to `argv[2]`, prints nothing on success, and exits `0`.
- For malformed input (missing required keys, contradictory relationships, self-relationships, non-string AS identifiers) the program writes nothing to the output path and exits with status `2`.
- The output file uses UTF-8 and ends with a newline.
