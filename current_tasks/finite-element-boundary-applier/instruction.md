# Finite Element Boundary Applier

The finite-element boundary-condition CLI in `/workspace/femboundary/apply.py` currently ignores the model. Fix it so it expands node/component targets, accumulates loads, applies simultaneous Dirichlet displacement elimination, and writes the modified linear system.

Run shape, using the system-wide Python installed in the image:

```bash
python -m femboundary.apply /workspace/input.json /workspace/output.json
```

The input file is a JSON object with this schema:

```json
{
  "nodes": ["n1", "n2"],
  "components": ["ux", "uy"],
  "node_sets": {"left": ["n1"], "right": ["n2"]},
  "stiffness": [[10.0, -2.0, 0.0, 0.0], [-2.0, 8.0, 0.0, 0.0], [0.0, 0.0, 5.0, -1.0], [0.0, 0.0, -1.0, 5.0]],
  "loads": [
    {"target": {"node": "n2", "component": "ux"}, "value": 3.0},
    {"target": {"set": "right", "components": ["uy"]}, "value": -2.0}
  ],
  "dirichlet": [
    {"target": {"node": "n1", "component": "ux"}, "value": 0.1}
  ]
}
```

`node_sets`, `loads`, and `dirichlet` are optional and default to empty. Degrees of freedom are ordered by each node in `nodes`, then each component in `components`; a DOF name is `"node.component"`.

Every load or Dirichlet target must be one of these exact target shapes:

```json
{"dof": "n1.ux"}
{"node": "n1", "component": "ux"}
{"set": "left", "components": ["ux", "uy"]}
```

A set target expands to every listed component on every node in the named set. Load values are added to every expanded DOF. Dirichlet values prescribe every expanded DOF. Repeated Dirichlet prescriptions for the same DOF with the same numeric value are allowed and collapse to one prescription. Repeated prescriptions with different values are an error.

Build the original load vector by summing all loads in input order. Then apply all unique Dirichlet prescriptions simultaneously to the original stiffness matrix `K` and original load vector `F`:

```text
F_modified[j] = F[j] - sum(K[j][p] * prescribed_value[p] for every prescribed p)
```

After this RHS adjustment, zero each prescribed row and column, set each prescribed diagonal entry to `1.0`, and set each prescribed RHS entry to the prescribed value. This rule must preserve matrix symmetry and must use the original `K` for the RHS adjustment, not an incrementally zeroed matrix.

The success output JSON must be:

```json
{
  "ok": true,
  "errors": [],
  "dofs": ["n1.ux", "n1.uy", "n2.ux", "n2.uy"],
  "modified_stiffness": [[1.0, 0.0, 0.0, 0.0], [0.0, 8.0, 0.0, 0.0], [0.0, 0.0, 5.0, -1.0], [0.0, 0.0, -1.0, 5.0]],
  "modified_load": [0.1, 0.2, 3.0, -2.0],
  "prescribed": [{"dof": "n1.ux", "value": 0.1}],
  "applied_loads": [{"dof": "n2.ux", "value": 3.0}, {"dof": "n2.uy", "value": -2.0}]
}
```

All output numbers must be rounded to six decimal places. `prescribed` and `applied_loads` must be sorted by DOF order; `applied_loads` includes only DOFs with nonzero total original load.

On invalid input, still write JSON and exit normally with:

```json
{
  "ok": false,
  "errors": [{"code": "bad_schema", "message": "human-readable detail"}],
  "dofs": [],
  "modified_stiffness": [],
  "modified_load": [],
  "prescribed": [],
  "applied_loads": []
}
```

Use these error codes where applicable: `bad_schema`, `duplicate_node`, `duplicate_component`, `unknown_node`, `unknown_component`, `unknown_set`, `bad_stiffness_shape`, and `conflicting_dirichlet`. Do not use third-party runtime packages or network access.
