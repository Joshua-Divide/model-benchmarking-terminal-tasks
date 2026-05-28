# OSPF Area Route Summarizer

Compute the network-wide OSPF routing table for a multi-area topology where
ABRs can summarize intra-area routes into the backbone. The starter at
`/workspace/ospfsum/route.py` is a stub. Replace it. Tests live in
`/workspace/tests/`. The verifier writes `1` (pass) or `0` (fail) to
`/logs/verifier/reward.txt`.

## CLI

```
python -m ospfsum.route INPUT.json OUTPUT.json
```

Exit code `0` on any well-formed payload. Exit code `2` only on unreadable
JSON.

## Input schema

```json
{
  "areas": [
    {"id": "0.0.0.0", "is_backbone": true},
    {"id": "0.0.0.1"},
    {"id": "0.0.0.2"}
  ],
  "routers": [
    {"id": "R1", "areas": ["0.0.0.0", "0.0.0.1"]},
    {"id": "R2", "areas": ["0.0.0.0", "0.0.0.2"]},
    {"id": "R3", "areas": ["0.0.0.1"]}
  ],
  "routes": [
    {"prefix": "10.0.0.0/24", "area": "0.0.0.1", "via_router": "R3", "cost": 5, "type": "intra-area"},
    {"prefix": "10.0.1.0/24", "area": "0.0.0.1", "via_router": "R3", "cost": 7, "type": "intra-area"},
    {"prefix": "192.168.0.0/16", "area": "0.0.0.0", "via_router": "R1", "cost": 30, "type": "external"}
  ],
  "summaries": [
    {"area": "0.0.0.1", "abr": "R1", "prefix": "10.0.0.0/22", "metric": 9}
  ]
}
```

- IPv4 prefixes in CIDR form.
- `type` is `"intra-area"` or `"external"`.
- `summaries` declares one or more ABRs aggregating intra-area routes from
  a non-backbone area into the backbone.

## Algorithm

1. **Validate.** Errors abort with `routing_table: []`, `summaries_emitted:
   []`.
   - `missing_backbone`: no area with `is_backbone: true` or with id
     `"0.0.0.0"`.
   - `non_backbone_isolated`: a non-backbone area whose `routers` list
     contains no router that ALSO has the backbone area in its `areas`.
   - `unknown_area_in_route`: a route's `area` isn't in `areas`.
   - `unknown_router_in_route`: a route's `via_router` isn't in `routers`.
   - `summary_abr_not_in_area`: a summary's `abr` isn't a router that
     participates in BOTH the summary's `area` and the backbone.

2. **Apply summaries.** For each summary `(area, abr, prefix, metric)`:
   - All intra-area routes in that area whose `prefix` is **contained in**
     (i.e. is a more-specific or equal prefix to) the summary prefix are
     **suppressed** from inter-area visibility (they remain as intra-area
     in their home area).
   - The summary is emitted as one `summary` route into the backbone with
     `via_router = abr`, `cost = metric`.

3. **Compute the network-wide routing table.** For each (prefix, area)
   combination, take the candidate routes:
   - intra-area routes are visible only within their `area`.
   - summary routes are visible in every area except the originating one
     (but for this task we emit a single network-wide view: include them).
   - external routes are visible everywhere.

   Collapse to one row per prefix by selecting:
   - Lowest *type preference*: `intra-area` = 1, `summary` = 2,
     `external` = 3.
   - Then lowest `cost`.
   - Then lex-smallest `via_router`.

   Note: an intra-area route can co-exist with a summary that covers it —
   the intra-area route should win on the type preference. Tests cover
   this.

## Output schema

```json
{
  "routing_table": [
    {"prefix": "10.0.0.0/24", "via_router": "R3", "cost": 5, "type": "intra-area"},
    {"prefix": "10.0.0.0/22", "via_router": "R1", "cost": 9, "type": "summary"},
    {"prefix": "192.168.0.0/16", "via_router": "R1", "cost": 30, "type": "external"}
  ],
  "summaries_emitted": [
    {"area": "0.0.0.1", "abr": "R1", "prefix": "10.0.0.0/22", "metric": 9}
  ],
  "errors": [],
  "valid": true
}
```

- `routing_table` ordered by `prefix` lex ascending.
- `summaries_emitted` ordered by `(area, prefix)` ascending — only those
  for which validation passed.

`valid` is `true` iff `errors` is empty.
