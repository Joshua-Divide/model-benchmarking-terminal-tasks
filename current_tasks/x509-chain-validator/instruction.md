<!-- harbor-task x509-chain-validator -->
## Brief

The placeholder validator at `/workspace/certchain/verify.py` returns a constant `{"valid": true}` regardless of input. Replace it with a real X.509-style chain validator that enforces the rules below.

Command line (do not change):

```bash
python -m certchain.verify INPUT.json OUTPUT.json
```

The reviewer runs the validator with the system-wide Python in the container. Use only the Python standard library. Implementation belongs in `/workspace/certchain/verify.py`.

## Input

```json
{
  "trust_anchors": ["root-ca"],
  "certificates": [
    {
      "id": "root-ca",
      "subject": "CN=Root CA, O=Acme",
      "issuer": "CN=Root CA, O=Acme",
      "ski": "AABB",
      "aki": null,
      "not_before": "2020-01-01T00:00:00Z",
      "not_after": "2030-01-01T00:00:00Z",
      "is_ca": true,
      "max_path_len": null,
      "key_usage": ["keyCertSign", "digitalSignature"],
      "eku": ["serverAuth", "clientAuth"],
      "permitted_dns_subtrees": ["example.com"],
      "excluded_dns_subtrees": [],
      "san_dns": []
    }
  ],
  "verification": {
    "leaf_id": "leaf-1",
    "purpose": "serverAuth",
    "hostname": "www.example.com",
    "at_time": "2025-06-15T12:00:00Z"
  }
}
```

Field rules:

- All timestamps are RFC 3339 with `Z` (UTC). Comparisons are inclusive on `not_before` and `not_after`.
- `id` values are unique across `certificates`.
- `subject` and `issuer` are normalised string-equality compared (no parsing into RDNs); whitespace is preserved exactly.
- `ski` (Subject Key Identifier) and `aki` (Authority Key Identifier) are arbitrary hex strings. The root certificate's `aki` may be `null` or equal to its own `ski` (self-signed).
- `is_ca` is the basicConstraints `cA` boolean.
- `max_path_len` is the basicConstraints `pathLenConstraint`. `null` means no constraint. The value bounds the number of **intermediate CA certificates** that may appear below this CA in the chain (not counting the leaf and not counting this CA itself).
- `key_usage` is a list of strings drawn from `digitalSignature`, `keyCertSign`, `keyEncipherment`, `cRLSign`, `dataEncipherment`. An empty list means "no key usage extension present" — treated as permissive.
- `eku` is a list of strings drawn from `serverAuth`, `clientAuth`, `codeSigning`, `emailProtection`, `timeStamping`. An empty list means "no EKU extension present" — treated as permissive.
- `permitted_dns_subtrees` and `excluded_dns_subtrees` are arrays of DNS labels. They apply only to CA certificates. A subtree `host.example.com` matches the exact name `host.example.com` and any name `*.host.example.com` (case-insensitive). The constraint cumulates down the chain (intersection of permitted, union of excluded).
- `san_dns` is the leaf's Subject Alternative Name DNS entries. Wildcards `*.example.com` are supported and match exactly one DNS label in the leftmost position.

## Output

```json
{
  "valid": true,
  "chain": ["leaf-1", "intermediate-1", "root-ca"],
  "depth": 3,
  "errors": []
}
```

When invalid:

```json
{
  "valid": false,
  "chain": ["leaf-1", "intermediate-1", "root-ca"],
  "depth": 3,
  "errors": [
    {"cert_id": "intermediate-1", "kind": "expired", "detail": "..."}
  ]
}
```

`chain` lists certificates from leaf (index 0) to root inclusive. `depth` is `len(chain)`. `errors` is the full list of every rule violation, in the order they were detected during the leaf-to-root sweep followed by the cumulative checks. `valid` is `true` iff `errors` is empty.

## Error kinds

Emit one of these strings as `kind`:

- `unknown_leaf` — `verification.leaf_id` does not match any certificate id. Emitted with `cert_id = verification.leaf_id` and is the only error in this case.
- `incomplete_chain` — chain-building cannot terminate at a trust anchor.
- `untrusted_root` — chain terminates at a self-signed certificate that is not in `trust_anchors`.
- `expired` — `at_time > not_after`.
- `not_yet_valid` — `at_time < not_before`.
- `issuer_subject_mismatch` — `cert.issuer != parent.subject`.
- `aki_ski_mismatch` — `cert.aki` is non-null and does not equal `parent.ski`.
- `not_ca` — an intermediate (non-leaf, non-root) certificate has `is_ca = false`.
- `missing_key_cert_sign` — an intermediate or root used to sign a child but does not list `keyCertSign` in `key_usage`. (Empty `key_usage` is permissive and does **not** trigger this.)
- `max_path_len_exceeded` — the number of intermediate CAs below this CA exceeds its `max_path_len`.
- `eku_intersection_empty` — the intersection of all certificate EKUs along the chain (excluding empty-EKU certs) does not contain `verification.purpose`. Skip this check if every cert has empty EKU.
- `name_constraint_excluded` — a leaf SAN entry matches some `excluded_dns_subtrees` entry collected from CAs in the chain.
- `name_constraint_not_permitted` — the chain has at least one CA with non-empty `permitted_dns_subtrees`, and a leaf SAN entry does not match any cumulatively permitted subtree.
- `hostname_not_covered` — `verification.hostname` is not covered by any of the leaf's `san_dns` entries (after wildcard expansion).

## Chain building

1. Locate the leaf by `id`. If not found, emit `unknown_leaf` and stop (no other errors).
2. Walk up: at each step, find a certificate whose `subject == current.issuer` AND (`current.aki` is null OR equals candidate's `ski`). If no candidate exists, emit `incomplete_chain` and stop.
3. Stop when the current certificate is self-signed (subject == issuer AND (aki is null OR aki == ski)). If that cert's id is in `trust_anchors`, the chain is complete; otherwise emit `untrusted_root`.

If multiple chain-building candidates exist at any step, pick the candidate with the smallest `id` lexicographically — this keeps the chain deterministic across implementations.

## Error ordering

Errors are appended in this order:

1. Sweep the chain leaf→root and at each cert apply these checks in this exact order:
   `expired`, `not_yet_valid`, `issuer_subject_mismatch`, `aki_ski_mismatch`, `not_ca` (only for intermediates), `missing_key_cert_sign` (only for certs that sign a child below them).
2. Walk the chain root→leaf and at each CA cert apply `max_path_len_exceeded` if its `max_path_len` is exceeded by the intermediate-CA count below it.
3. Apply `eku_intersection_empty`.
4. Apply `name_constraint_excluded` for every leaf SAN entry that matches any excluded subtree (one error per offending SAN entry; `detail` is the SAN entry).
5. Apply `name_constraint_not_permitted` similarly.
6. Apply `hostname_not_covered`.

The chain itself is emitted regardless of how many errors are present.

## Exit codes

- `0` — output written successfully (the program does not exit non-zero just because `valid` is `false`).
- `2` — input is unparseable (missing required keys, malformed timestamps, duplicate ids, malformed input JSON). Nothing is written to the output path in this case.
