<!-- harbor-task stp-bridge-converger -->
## Goal

`/workspace/stpconverge/converge.py` currently returns a hard-coded skeleton. Implement the 802.1D Spanning Tree convergence algorithm so it computes the final stable port roles for an arbitrary bridged network.

Command-line shape (unchanged):

```bash
python -m stpconverge.converge TOPOLOGY.json STATE.json
```

The verifier runs the program using the system-wide Python interpreter installed in the container. Implementation must remain in `/workspace/stpconverge/converge.py`. Use only the Python standard library.

## Topology input

```json
{
  "bridges": [
    {
      "id": "B1",
      "priority": 32768,
      "mac": "00:11:22:aa:bb:cc",
      "ports": [
        {"port_id": 1, "cost": 4},
        {"port_id": 2, "cost": 19}
      ]
    }
  ],
  "links": [
    {"a": {"bridge_id": "B1", "port_id": 1}, "b": {"bridge_id": "B2", "port_id": 3}}
  ]
}
```

Rules on the input:

- A **Bridge ID** is the lexicographic tuple `(priority, normalized_mac)`. The MAC is normalised by lowercasing and is treated as 6 octets separated by `:`. Two bridges may share a priority but they must not share a normalised MAC; if they do, exit with status `2`.
- A **Port ID** is unique within its bridge. Every port belongs to exactly one bridge.
- `cost` is an integer ≥ `1` and ≤ `200_000_000`. Smaller cost is better.
- A **link** is an unordered association between two ports on different bridges. Each port participates in at most one link. A port that does not appear in any `links` entry is *not part of the spanning tree* and is reported with role `disabled` and state `disabled`.
- If a port appears in more than one link, exit with status `2`.
- If a link references a bridge or port id that doesn't exist, exit with status `2`.
- Self-links (both endpoints on the same bridge) are forbidden; exit with status `2`.

## State output

Produce one JSON object with exactly these top-level keys:

```json
{
  "root_bridge_id": "B1",
  "bridges": [
    {"bridge_id": "B1", "root_path_cost": 0, "root_port": null}
  ],
  "ports": [
    {"bridge_id": "B1", "port_id": 1, "role": "designated", "state": "forwarding"}
  ]
}
```

Field semantics:

- `root_bridge_id` is the id of the elected root bridge.
- `bridges[*].root_port` is the `port_id` (integer) the bridge uses to reach the root. For the root bridge itself, `root_port` is `null` (JSON null) and `root_path_cost` is `0`.
- `bridges[*]` is ordered by ascending Bridge ID (priority then mac).
- `ports[*]` is ordered first by Bridge ID ascending, then by ascending `port_id`.
- `role` ∈ {`root`, `designated`, `blocked`, `disabled`}.
- `state` ∈ {`forwarding`, `blocking`, `disabled`}. The mapping is:
  - `root` and `designated` → `forwarding`
  - `blocked` → `blocking`
  - `disabled` → `disabled`

## Algorithm

1. **Root election.** Lowest Bridge ID wins. All ports of the root bridge are `designated`.
2. **Root path costs.** Run Dijkstra (or equivalent) from the root over the link graph. The cost of traversing a link is the cost of the *receiving* port — i.e. the port on the bridge *closer to the root, but on the receiving side*. For each non-root bridge `X`, the root path cost is `min over all root-paths P of (sum of port costs on the receiving side at each hop)`. In practice: for a link `A.p ↔ B.q`, if BPDUs flow from `A` to `B`, the cost added at `B`'s end is `q.cost`.
3. **Root port.** For each non-root bridge, the root port is the port whose received BPDU offers the lowest *advertised root path cost + that port's cost*. Tiebreakers in order:
   1. Lower advertised root path cost + own port cost.
   2. Lower **sender Bridge ID** (the neighbour at the other end of the link).
   3. Lower **sender Port ID** (the neighbour's port id).
   4. Lower own port id.
4. **Designated port per link.** For each link `A.p ↔ B.q`, compute each side's "advertised cost" = its own root path cost. The side with lower advertised cost is designated; the other side becomes `root` or `blocked`. Tiebreakers:
   1. Lower advertised root path cost.
   2. Lower Bridge ID.
   3. Lower Port ID.
   The root port determined in step 3 always wins designation conflicts on its own link (i.e. a non-designated port that is also the bridge's root port is `root`, never `blocked`).
5. **Blocked.** Any non-designated, non-root port that is on a link is `blocked`.
6. **Disabled.** Any port not on any link is `disabled`.

## Determinism and exit codes

- A bridge that is unreachable from the root produces a separate connected component. In that component, run the same algorithm with that component's lowest Bridge ID as the local root. Report it normally — there is no global "unreachable" flag, but the `root_bridge_id` is the global lowest-ID bridge regardless.
- Wait — to keep the task tractable, the input is guaranteed to be connected through `links`. If the graph is disconnected, exit with status `2` and write nothing.
- On success, write the JSON output, print nothing, and exit `0`. The file is UTF-8 with a trailing newline.
