# Genomic CIGAR Left Aligner

The normalization utility at `/workspace/cigalign/leftalign.py` is a stub.
Replace it with a deterministic JSON CLI for simple small-indel alignments. The
verifier uses system-wide Python and pytest from the Docker image.

## CLI

```
python -m cigalign.leftalign INPUT.json OUTPUT.json
```

Return `0` for readable JSON payloads. Return `2` only when the input JSON
cannot be read or the CLI arguments are wrong.

## Input schema

```json
{
  "reference": "ACACACAC",
  "records": [
    {"id": "r1", "pos": 4, "cigar": "2M2I2M", "read": "ACACAC"}
  ]
}
```

`reference` is an uppercase DNA string. `pos` is a zero-based reference offset
where the CIGAR alignment starts. CIGAR supports only `M`, `I`, and `D`. Each
record must contain exactly one contiguous indel event after adjacent operations
of the same type are coalesced. Soft clips, hard clips, substitutions, skipped
reference, and multiple separated indels are errors.

## Normalization

Replay the CIGAR against `reference` and `read`.

- `M` consumes reference and read and the bases must match exactly.
- `I` consumes read only and represents inserted bases at the current reference
  cursor.
- `D` consumes reference only and represents deleted reference bases starting at
  the current reference cursor.

Left-align an insertion by rotating its inserted sequence one base left while
the reference base immediately before the current insertion position equals the
last inserted base. Left-align a deletion by rotating the deleted sequence one
base left while the reference base immediately before the current deletion
position equals the last deleted base. Stop at reference offset `0`.

## Output schema

```json
{
  "records": [
    {
      "id": "r1",
      "pos": 0,
      "op": "I",
      "ref": "",
      "alt": "AC",
      "cigar": "2I"
    }
  ],
  "errors": [],
  "valid": true
}
```

For insertions, `ref` is `""`, `alt` is the normalized inserted sequence, and
`cigar` is `<len>I`. For deletions, `ref` is the normalized deleted reference
sequence, `alt` is `""`, and `cigar` is `<len>D`. Output records must remain in
input order, omitting records that have errors. Error entries are `{"id":
"...", "kind": "...", "detail": "..."}` with kinds `invalid_record`,
`invalid_cigar`, `reference_mismatch`, `out_of_bounds`, `multiple_indels`, and
`no_indel`. `valid` is `true` iff no errors were emitted.
