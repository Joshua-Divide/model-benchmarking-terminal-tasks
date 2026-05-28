# Kafka Cooperative Rebalance Planner

Plan a partition reassignment across a Kafka consumer group using the
`cooperative-sticky` two-phase protocol (or `eager` as the comparison case).
A stub lives at `/workspace/kafkarebal/plan.py`. Replace it with a correct
implementation. Tests live in `/workspace/tests/`. The verifier writes `1`
(pass) or `0` (fail) to `/logs/verifier/reward.txt`.


The verifier runs pytest with the system-wide Python interpreter installed in the task image. Use only the Python standard library.

## CLI

```
python -m kafkarebal.plan INPUT.json OUTPUT.json
```

Exit code `0` for any well-formed payload; errors go into the output object.
Exit code `2` only on unreadable JSON / missing required top-level keys.

## Input schema

```json
{
  "topics": [
    {"name": "orders", "partitions": 6},
    {"name": "events", "partitions": 4}
  ],
  "consumers": [
    {
      "id": "c1",
      "subscribed": ["orders", "events"],
      "owned": [{"topic": "orders", "partition": 0}, {"topic": "orders", "partition": 1}]
    },
    {"id": "c2", "subscribed": ["orders"], "owned": [{"topic": "orders", "partition": 2}]},
    {"id": "c3", "subscribed": ["events"], "owned": []}
  ],
  "generation": 7,
  "protocol": "cooperative-sticky"
}
```

`protocol` is one of `"cooperative-sticky"` or `"eager"`.

## Algorithm

For each topic-partition (TP), the *candidate set* is the set of consumers
whose `subscribed` list contains the topic. If a TP has an empty candidate
set, it goes into `unassigned` and is removed from further planning.

For each consumer, compute its **target count**:

1. Let `assignable[c]` = total partitions on topics in `c.subscribed`.
2. Let `subscribers[t]` = number of consumers subscribed to topic `t`.
3. Target is computed by first awarding each consumer `floor(P_t / N_t)` for
   each topic they subscribe to (where `P_t` = partitions of topic `t`,
   `N_t` = subscribers of topic `t`). The leftover `P_t mod N_t` partitions
   for each topic go one each to consumers ordered by id ascending until the
   topic's leftovers are exhausted (skipping consumers not subscribed to that
   topic).

The result is a *per-(topic, partition) target consumer* table.

**Sticky retention.** For each consumer `c` and each owned TP `tp`:

- If `tp.topic not in c.subscribed`: revoke.
- Else if `tp` is targeted to a different consumer: revoke from `c`.
- Else: retain (this TP stays in `c.next_owned`).

**Two-phase emission.**

- `cooperative-sticky`:
  - `next_owned[c]` contains only retained TPs (no TPs newly granted this
    round).
  - Any TP not currently retained (newly assigned or freshly revoked) goes
    into `pending_assignment` with its `target_consumer`.
- `eager`:
  - Every consumer revokes their entire prior `owned`.
  - `next_owned[c]` contains the full target assignment immediately.
  - `pending_assignment` is empty.

`generation` in output equals input `generation + 1`.

## Determinism

- `assignments` ordered by consumer `id` ascending.
- Each consumer's `next_owned` ordered by `(topic, partition)` ascending.
- Each consumer's `revoked` ordered by `(topic, partition)` ascending.
- `pending_assignment` ordered by `(topic, partition)` ascending.
- `unassigned` ordered by `(topic, partition)` ascending.

## Output schema

```json
{
  "generation": 8,
  "protocol": "cooperative-sticky",
  "assignments": [
    {
      "consumer": "c1",
      "next_owned": [{"topic": "orders", "partition": 0}],
      "revoked": [{"topic": "orders", "partition": 1}]
    }
  ],
  "pending_assignment": [
    {"topic": "events", "partition": 0, "target_consumer": "c3"}
  ],
  "unassigned": [],
  "errors": [],
  "valid": true
}
```

## Error kinds

- `unknown_topic`: a consumer subscribes to a topic not in `topics`. The
  subscription is dropped silently for planning; one error entry per case.
- `partition_owned_twice`: two consumers list the same TP in their `owned`.
  Both ownerships are treated as if neither was owning it (so the TP will be
  assigned fresh by `pending_assignment` or `next_owned` per protocol).
- `duplicate_consumer_id`: two consumers share `id`. Both are dropped from
  planning; one error entry per duplicate pair.
- `unknown_protocol`: `protocol` is neither `cooperative-sticky` nor `eager`.

`valid` is `true` iff `errors` is empty.

A consumer with an empty `subscribed` after `unknown_topic` cleanup is still
emitted in `assignments` with empty `next_owned` and any prior owned TPs in
`revoked`.
