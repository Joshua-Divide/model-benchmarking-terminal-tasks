# Postgres EXPLAIN Cost Analyzer

Given a Postgres `EXPLAIN (FORMAT JSON, ANALYZE)` plan tree, compute summary
statistics and flag rows-blowup and hot-cost nodes. The starter at
`/workspace/pgcost/analyze.py` is a stub. Replace it. Tests live in
`/workspace/tests/`. The verifier writes `1` (pass) or `0` (fail) to
`/logs/verifier/reward.txt`.


The verifier runs pytest with the system-wide Python interpreter installed in the task image. Use only the Python standard library.

## CLI

```
python -m pgcost.analyze INPUT.json OUTPUT.json
```

Exit code `0` for any well-formed payload; errors go in the output. Exit
code `2` only on unreadable JSON.

## Input schema

```json
{
  "plan": {
    "Node Type": "Limit",
    "Total Cost": 200.5,
    "Plan Rows": 100,
    "Actual Rows": 100,
    "Parallel Aware": false,
    "Workers Planned": 0,
    "Plans": [
      {
        "Node Type": "Seq Scan",
        "Total Cost": 180.0,
        "Plan Rows": 1000,
        "Actual Rows": 50000,
        "Parallel Aware": true,
        "Workers Planned": 3,
        "Plans": []
      }
    ]
  },
  "thresholds": {
    "row_blowup_factor": 5.0,
    "hot_cost_pct": 50.0
  }
}
```

`Total Cost` is cumulative — Postgres-style, it includes children. Every
node has `Plans` (possibly empty). `Workers Planned` is an integer >= 0.

## Computation

For each node, compute:

- **self_cost** = `Total Cost` − sum of children's `Total Cost`.
- If `Parallel Aware` is `true` and `Workers Planned > 0`: divide
  `self_cost` by `(Workers Planned + 1)` (the leader plus workers).
- **subtree_total** = sum of `self_cost` of self and all descendants (this
  is the *adjusted* sum; it can differ from the root's `Total Cost` whenever
  any parallel-aware node was adjusted).
- **depth** = nodes from the root, root is depth 0.
- **path** = a list of `Node Type` strings from root to this node inclusive.

Flag the node as **row_blowup** if `Plan Rows > 0` AND
`Actual Rows / Plan Rows >= row_blowup_factor`. Compute
`ratio = Actual Rows / Plan Rows` (float, no rounding).

Flag the node as **hot_node** if `100 * self_cost / subtree_total_root >=
hot_cost_pct`, where `subtree_total_root` is the subtree total of the root.
Both `subtree_total_root > 0` and `self_cost > 0` are required (otherwise
the node is not hot).

## Output schema

```json
{
  "total_cost": 200.5,
  "subtree_total_adjusted": 95.5,
  "max_depth": 1,
  "blowups": [
    {"node_type": "Seq Scan", "planned": 1000, "actual": 50000, "ratio": 50.0, "path": ["Limit", "Seq Scan"]}
  ],
  "hot_nodes": [
    {"node_type": "Seq Scan", "self_cost": 45.0, "share_pct": 47.12, "path": ["Limit", "Seq Scan"]}
  ],
  "errors": [],
  "valid": true
}
```

- `total_cost` is the root's `Total Cost` as given.
- `subtree_total_adjusted` is the parallel-aware-adjusted sum across the
  whole tree.
- `max_depth` is the depth of the deepest node (depth of the root is 0).
- `share_pct` in `hot_nodes` is rounded to 2 decimals.
- `ratio` in `blowups` is rounded to 2 decimals.
- `blowups` ordered by descending `ratio`, then by `path` ascending.
- `hot_nodes` ordered by descending `share_pct`, then by `path` ascending.

## Errors

- `negative_cost`: any node has `Total Cost < 0`. Emit one per offending
  node. Still produce results from the remaining tree.
- `child_exceeds_parent_total`: a node's children's summed `Total Cost`
  exceeds the node's `Total Cost`. Emit one per case (this would make
  `self_cost` negative, which we clamp to 0 for downstream stats).

`valid` is `true` iff `errors` is empty.
