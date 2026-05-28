# Kerberos Ticket Auditor

Audit a batch of Kerberos tickets (TGT, TGS, S4U2Self, S4U2Proxy) against a
KDC's policy. The starter at `/workspace/krbcheck/audit.py` is a stub.
Replace it with a correct implementation. Tests live in `/workspace/tests/`.
The verifier writes `1` (pass) or `0` (fail) to `/logs/verifier/reward.txt`.


The verifier runs pytest with the system-wide Python interpreter installed in the task image. Use only the Python standard library.

## CLI

```
python -m krbcheck.audit INPUT.json OUTPUT.json
```

Exit code `0` for any well-formed payload. Exit code `2` only on unreadable
JSON.

## Input schema

```json
{
  "principals": ["alice@CORP", "svc/web@CORP", "krbtgt/CORP@CORP"],
  "kdc": {
    "clock_now": 1000,
    "max_skew_sec": 300,
    "ticket_lifetime_max": 36000,
    "supported_enctypes": ["aes256-cts", "rc4-hmac"]
  },
  "tickets": [
    {
      "id": "t1",
      "kind": "TGT",
      "client": "alice@CORP",
      "server": "krbtgt/CORP@CORP",
      "issued_at": 900,
      "starttime": 900,
      "endtime": 5000,
      "renew_till": 12000,
      "enctype": "aes256-cts",
      "flags": ["forwardable", "renewable"],
      "pac_sids": ["S-1-5-21-1-2-3"],
      "evidence_ticket": null,
      "delegated_for": null
    }
  ]
}
```

`evidence_ticket` references another ticket by `id`. It is `null` for tickets
that are not S4U2Proxy. `delegated_for` records the impersonated principal
(for S4U2 flows); `null` otherwise. `kind` is one of `"TGT"`, `"TGS"`,
`"S4U2Self"`, `"S4U2Proxy"`.

## Audit rules

Apply these in order; if a ticket triggers any rule it goes into `errors` and
is excluded from `valid_tickets`.

1. **unknown_principal**: `client` or `server` is not in `principals`.
2. **clock_skew**: `abs(issued_at - kdc.clock_now) > kdc.max_skew_sec`.
3. **lifetime_exceeded**: `endtime - starttime > kdc.ticket_lifetime_max`.
4. **renew_window_invalid**: `renew_till < endtime`.
5. **unsupported_enctype**: `enctype` not in `kdc.supported_enctypes`.
6. **tgt_server_wrong**: kind is `"TGT"` but `server` does not equal
   `"krbtgt/REALM@REALM"`, where `REALM` is the realm portion of `client`
   (text after `@`).
7. **s4u2self_not_forwardable**: kind is `"S4U2Self"` and `"forwardable"` is
   not in `flags`.
8. **s4u2self_delegate_mismatch**: kind is `"S4U2Self"` and `delegated_for`
   is not equal to `client`.
9. **s4u2proxy_no_evidence**: kind is `"S4U2Proxy"` and `evidence_ticket` is
   `null` or refers to a missing ticket id.
10. **s4u2proxy_evidence_wrong_kind**: kind is `"S4U2Proxy"` and the
    referenced evidence ticket's kind is not `"S4U2Self"`.
11. **s4u2proxy_evidence_client_mismatch**: kind is `"S4U2Proxy"` and the
    evidence ticket's `client` is not equal to this ticket's `client`.
12. **s4u2proxy_not_forwardable**: kind is `"S4U2Proxy"` and `"forwardable"`
    is not in flags.
13. **pac_sid_mismatch**: across all tickets for the same `client`, the set
    of `pac_sids` is not identical. Emit one error per *ticket* whose PAC
    differs from the first (in input order) ticket for that client.

Each error record has shape:

```json
{"ticket": "t1", "kind": "clock_skew", "detail": "abs(900-2000)>300"}
```

## Output schema

```json
{
  "valid_tickets": ["t2", "t3"],
  "errors": [{"ticket": "t1", "kind": "clock_skew", "detail": "..."}],
  "valid": true
}
```

- `valid_tickets` is the list of ticket ids that triggered no error, in input
  order.
- `errors` is in input order over tickets. If a ticket triggers multiple
  rules, only the first (in the rule order above) is reported for it.
- `valid` is `true` iff `errors` is empty.
