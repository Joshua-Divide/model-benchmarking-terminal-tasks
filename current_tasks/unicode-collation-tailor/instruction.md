# Unicode Collation Tailor

The collation helper at `/workspace/ucollate/tailor.py` is a stub. Replace it
with a deterministic JSON CLI that can sort strings using a small, explicit
tailoring table. The verifier uses the system-wide Python and pytest installed
in the image.

## CLI

```
python -m ucollate.tailor INPUT.json OUTPUT.json
```

Return exit code `0` for readable JSON payloads, even when individual items are
invalid. Return `2` only when the JSON file cannot be read or the CLI shape is
wrong.

## Input schema

```json
{
  "rules": {
    "base_order": ["a", "b", "c", "ch", "d"],
    "contractions": {"ch": "ch"},
    "expansions": {"æ": ["a", "e"]},
    "ignore": [" ", "-", "'"],
    "case_first": "lower"
  },
  "items": ["cada", "chico"],
  "comparisons": [{"id": "c1", "left": "æon", "right": "aeron"}]
}
```

`base_order` lists collation elements from smallest to largest. Elements may be
single characters or contraction tokens. `contractions` maps source substrings
to one collation element, and the scanner must prefer the longest matching
source substring at each position. `expansions` maps one source character to a
list of collation elements. Characters in `ignore` are skipped entirely before
weights are built. `case_first` is `"lower"`, `"upper"`, or `"off"`.

If `rules` is absent, use an empty tailoring table. If `comparisons` is absent,
use an empty list.

## Collation behavior

Build a key as three arrays:

- `primary`: element ranks from `base_order`, starting at `1`. Unknown base
  characters sort after known elements by Unicode code point. Combining marks do
  not add primary weight.
- `secondary`: canonical accent weights. Normalize each source unit with NFD;
  each combining mark contributes its Unicode code point. Plain letters have no
  secondary weight at that position. This makes `e < é` when primary weights tie.
- `tertiary`: case weights per cased character. For `"lower"`, lowercase sorts
  before uppercase. For `"upper"`, uppercase sorts before lowercase. For
  `"off"`, case adds no weight.

Compare keys lexicographically by `primary`, then `secondary`, then `tertiary`,
then by original input text as a deterministic final tiebreaker. Sorting must be
stable for equal keys.

## Output schema

```json
{
  "sorted": ["cada", "chico"],
  "keys": {
    "cada": {"primary": [3, 1, 4, 1], "secondary": [], "tertiary": [0, 0, 0, 0]}
  },
  "comparisons": [{"id": "c1", "sign": -1}],
  "errors": [],
  "valid": true
}
```

`sign` is `-1` when `left < right`, `0` when equal, and `1` when `left > right`
under the tailored key. Error entries are objects with `{"id": "...", "kind":
"...", "detail": "..."}`. Use `invalid_item` for non-string items and
`invalid_comparison` for malformed comparison records. `valid` is `true` iff
`errors` is empty.
