# Units Dimensional Normalizer

The module at `/workspace/unitnorm/normalize.py` is a stub. Replace it with a
JSON CLI that normalizes unit expressions to SI scale factors and dimension
vectors. The verifier uses system-wide Python and pytest.

## CLI

```
python -m unitnorm.normalize INPUT.json OUTPUT.json
```

Return `0` for readable JSON payloads. Return `2` only for unreadable JSON or a
wrong CLI shape.

## Input schema

```json
{
  "quantities": [
    {"id": "force", "value": 12, "unit": "kg*m/s^2"},
    {"id": "pressure", "value": 3.5, "unit": "kPa"}
  ],
  "comparisons": [{"id": "same", "left": "N", "right": "kg*m/s^2"}]
}
```

`unit` expressions support `*`, `/`, parentheses, and integer powers written as
`^N`, including negative powers. Multiplication may also be whitespace between
unit symbols. Division is left-associative, so `kg/m/s^2` means
`(kg/m)/s^2`.

Supported base units are `m`, `kg`, `s`, `A`, `K`, `mol`, `cd`, `rad`, and
`1`. Supported non-affine units include `g`, `min`, `h`, `L`, `Hz`, `N`, `Pa`,
`J`, `W`, `C`, `V`, `ohm`, `S`, `F`, `T`, and `Wb`. SI prefixes are `n`, `u`,
`m`, `c`, `k`, `M`, and `G` when applied to units where that is meaningful
(for example `cm`, `ms`, `kPa`, `MHz`). Reject affine temperature units `degC`
and `degF`.

Dimension vectors are objects with keys `M`, `L`, `T`, `I`, `Theta`, `N`, and
`J` for mass, length, time, current, thermodynamic temperature, amount, and
luminous intensity. Omit zero exponents from the output dimension object.

## Output schema

```json
{
  "quantities": [
    {
      "id": "force",
      "unit": "kg*m/s^2",
      "factor": 1.0,
      "si_value": 12.0,
      "dimension": {"M": 1, "L": 1, "T": -2},
      "canonical": "kg*m*s^-2"
    }
  ],
  "comparisons": [{"id": "same", "compatible": true, "factor_ratio": 1.0}],
  "errors": [],
  "valid": true
}
```

`factor` converts one input unit to SI base units. `si_value` is `value *
factor`. `canonical` renders positive dimensions first in order `M, L, T, I,
Theta, N, J`, using SI base symbols `kg, m, s, A, K, mol, cd`; negative powers
use `symbol^-N`. A dimensionless unit has `{}` and canonical `"1"`.

Errors are `{"id": "...", "kind": "...", "detail": "..."}` with kinds
`invalid_quantity`, `unknown_unit`, `invalid_syntax`, and `affine_unit`.
Invalid quantities and comparisons are omitted from their output sections.
`valid` is `true` iff no errors were emitted.
