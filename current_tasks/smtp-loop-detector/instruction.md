# SMTP Loop Detector

Analyze a batch of email messages with their `Received:` chains plus an MX
table and alias rules. Decide whether each message is delivered cleanly,
loops, or is rejected, and compute the terminal recipient set after alias
expansion. The starter at `/workspace/smtploop/scan.py` is a stub. Replace
it. Tests live in `/workspace/tests/`. The verifier writes `1` (pass) or
`0` (fail) to `/logs/verifier/reward.txt`.

## CLI

```
python -m smtploop.scan INPUT.json OUTPUT.json
```

Exit code `0` on any well-formed payload. Exit code `2` only on unreadable
JSON.

## Input schema

```json
{
  "messages": [
    {
      "id": "m1",
      "from": "alice@a.com",
      "to": "bob@b.com",
      "received_chain": [
        {"by": "mx1.b.com", "from_host": "out.a.com", "timestamp": 1000},
        {"by": "mx2.b.com", "from_host": "mx1.b.com", "timestamp": 1010}
      ]
    }
  ],
  "mx_table": {
    "a.com": [{"host": "mx1.a.com", "pref": 10}],
    "b.com": [{"host": "mx1.b.com", "pref": 5}, {"host": "mx2.b.com", "pref": 10}]
  },
  "aliases": {"bob@b.com": ["robert@b.com", "bob@c.com"]},
  "hop_max": 25
}
```

- The `received_chain` is in time order (earliest first), matching
  reverse-`Received:`-header order (since SMTP servers prepend, the input
  here is already normalized).
- `mx_table` maps recipient domain → list of MX records (host, preference).
- `aliases` maps an address to a list of next-hop addresses. An address
  not in `aliases` is a terminal (deliverable) address.
- `hop_max` is the global maximum number of `received_chain` entries any
  message may have before it is considered looping by hop count.

## Checks per message

In this order; the first matching issue determines `status`:

1. **hop_limit_exceeded** — `len(received_chain) > hop_max`.
2. **host_loop** — any `by` host appears twice in the chain.
3. **self_relay** — any received entry has `by == from_host`.
4. **chain_break** — for `i >= 1`, `chain[i].from_host != chain[i-1].by`
   (the chain is broken; from_host of step i should equal by of step i-1).
5. **unknown_mx** — the recipient domain (from `to`) is not in `mx_table`.
6. **alias_cycle** — alias expansion from `to` produces a cycle.

If any check above triggers, `status` is the corresponding kind (string),
and the message contributes an entry to `issues` with that kind and
detail. Multiple issues across the rules-list are NOT collected; we stop
at the first.

If no check triggers, `status = "ok"`. `final_recipients` is the sorted
list of terminal addresses reached by depth-first alias expansion from
`to`. If `status` is anything other than `"ok"`, `final_recipients` is
`[]`.

## Output schema

```json
{
  "verdicts": [
    {
      "id": "m1",
      "status": "ok",
      "final_recipients": ["bob@c.com", "robert@b.com"]
    }
  ],
  "errors": [],
  "valid": true
}
```

- `verdicts` ordered by message `id` ascending.
- `errors` records `kind` `duplicate_message_id` for any duplicate `id` in
  `messages`. Affected messages are still processed (last one wins for
  ordering).

`valid` is `true` iff `errors` is empty.
