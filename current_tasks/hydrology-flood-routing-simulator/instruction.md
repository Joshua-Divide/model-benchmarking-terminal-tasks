# Hydrology Flood Routing Simulator

The flood-routing CLI in `/workspace/floodroute/simulate.py` is a broken placeholder. Fix it so it validates a river network, routes inflow hydrographs with the Muskingum method, and writes deterministic node and reach hydrographs.

Run shape, using the system-wide Python installed in the image:

```bash
python -m floodroute.simulate /workspace/input.json /workspace/output.json
```

The input file is a JSON object with this schema:

```json
{
  "dt_hours": 1.0,
  "timesteps": 4,
  "nodes": ["A", "B", "C"],
  "inflows": {
    "A": [0.0, 10.0, 10.0, 0.0],
    "B": [0.0, 2.0, 2.0, 0.0]
  },
  "reaches": [
    {"id": "r1", "from": "A", "to": "C", "K_hours": 1.0, "X": 0.2, "initial_outflow": 0.0},
    {"id": "r2", "from": "B", "to": "C", "K_hours": 1.0, "X": 0.2}
  ]
}
```

`inflows` is optional and defaults to zero at every node. A missing node in `inflows` has a zero hydrograph. Each listed inflow hydrograph must have exactly `timesteps` numeric values. Reaches form a directed acyclic graph over `nodes`; route reaches in topological upstream-to-downstream order, preserving input order among reaches from the same upstream node.

For each reach, compute Muskingum coefficients with `dt = dt_hours`, `K = K_hours`, and `X = X`:

```text
denominator = K - K*X + 0.5*dt
C0 = (-K*X + 0.5*dt) / denominator
C1 = ( K*X + 0.5*dt) / denominator
C2 = ( K - K*X - 0.5*dt) / denominator
```

Validate the standard stability range `2*K*X <= dt <= 2*K*(1-X)`. `K_hours` must be positive and `X` must be between `0.0` and `0.5`, inclusive.

At each timestep, start each node flow with its external inflow for that timestep. Then process reaches in topological order. The reach input `I_t` is the current flow at its upstream node, including any upstream routed contributions already added during the same timestep. For timestep `0`, reach outflow is `initial_outflow` when provided, otherwise `I_0`. For later timesteps:

```text
O_t = C0*I_t + C1*I_(t-1) + C2*O_(t-1)
```

Add each reach outflow to its downstream node's current flow. The node hydrograph for a timestep is recorded after all reaches have been processed for that timestep.

The success output JSON must be:

```json
{
  "ok": true,
  "errors": [],
  "hydrographs": {"A": [0.0, 10.0], "B": [0.0, 2.307692]},
  "reach_flows": {"r1": [0.0, 2.307692]},
  "coefficients": {"r1": {"C0": 0.230769, "C1": 0.538462, "C2": 0.230769}},
  "peaks": [{"id": "node:A", "time_index": 1, "flow": 10.0}, {"id": "reach:r1", "time_index": 1, "flow": 2.307692}],
  "terminal_nodes": ["B"]
}
```

All numbers in the output must be rounded to six decimal places. `hydrographs` keys follow input node order. `reach_flows` and `coefficients` keys follow input reach order. `peaks` lists all nodes in input node order followed by all reaches in input reach order; ties use the earliest timestep. `terminal_nodes` lists nodes with no outgoing reach in input node order.

On invalid input, still write JSON and exit normally with:

```json
{
  "ok": false,
  "errors": [{"code": "bad_schema", "message": "human-readable detail"}],
  "hydrographs": {},
  "reach_flows": {},
  "coefficients": {},
  "peaks": [],
  "terminal_nodes": []
}
```

Use these error codes where applicable: `bad_schema`, `duplicate_node`, `duplicate_reach`, `unknown_node`, `bad_hydrograph_length`, `unstable_reach`, and `cycle_detected`. Do not use third-party runtime packages or network access.
