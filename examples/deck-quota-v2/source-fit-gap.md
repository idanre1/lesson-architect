# Quota service v2: fit-gap against the tbucket library

Synthetic example input for the deck-architect skill. Every name and number here is invented.

Owner: platform-gateway team. Tracking: QS-112 (v2 epic), QS-131 (fleet share), QS-140 (reload).

## 1. What v2 must do

| # | Requirement |
|---|---|
| R1 | Limit each tenant to a request rate with a burst, across the whole gateway fleet. |
| R2 | Limit each tenant on each route, inside the tenant limit. |
| R3 | A request may cost more than one token (cost set per route). |
| R4 | The fleet has N nodes behind a load balancer; nodes do not talk to each other per request. |
| R5 | A denied request gets HTTP 429 with a `Retry-After` header in whole seconds. |
| R6 | Rules change at run time without restarting nodes and without refilling every bucket. |
| R7 | A rule can run in shadow mode: decisions are counted but nothing is denied. |
| R8 | Every deny carries a reason the tenant can see. |
| R9 | Memory stays bounded with millions of idle tenant/route pairs. |

## 2. The tbucket library (v1), as used by the ingest service

- Token bucket per string key. State per bucket is 24 bytes: `tokens_milli` (int64), `last_refill_ns` (int64), `config_idx` (uint32), 4 bytes padding.
- Lazy refill: no timers. On each `take(key, n)` the bucket gains `rate * elapsed` tokens, capped at `burst`, then `n` tokens are taken if present.
- Fixed point: tokens are stored in milli-tokens; time comes from the monotonic clock in nanoseconds. Refill is `elapsed_ns * rate_milli_per_s / 1e9`, integer division.
- `take()` returns ALLOW or DENY and, on DENY, `wait_ns`: the time until `n` tokens will be present.
- Config table: key pattern to (rate, burst), loaded from a file. On reload the whole table is swapped atomically and every bucket is rebuilt full (tbucket.c, `tb_reload`).
- Idle buckets are evicted from an LRU once idle for more than twice their fill time; an evicted bucket comes back full, which is correct because it would have refilled anyway.
- Per-key counters: allowed, denied.

## 3. Mapping

| Req | tbucket feature | Class | What v2 needs on top |
|---|---|---|---|
| R1 | bucket per key, lazy refill, fixed point | small change | key = tenant id; rate and burst are the node's share (R4) |
| R2 | bucket per key | glue | second bucket per request; charge both or neither |
| R3 | `take(key, n)` | met | cost from the route rule |
| R4 | none | missing | node share = rule / live node count, recomputed on membership change |
| R5 | `wait_ns` on DENY | small change | max of the waits of the denying buckets, rounded up to seconds |
| R6 | atomic table swap | small change | 16-bit generation per rule; bucket state kept when the generation is unchanged |
| R7 | none | missing | shadow flag on the rule; decision counted, request allowed |
| R8 | ALLOW / DENY | small change | reason codes TENANT_LIMIT, ROUTE_LIMIT; NO_RULE is an allow |
| R9 | LRU idle eviction | met | same rule, applied to both bucket kinds |

## 4. Formats

v2 bucket state, 24 bytes, same size as tbucket:

| Offset | Field | Bits | tbucket |
|---|---|---|---|
| 0 | tokens_milli | 64 | same |
| 8 | last_refill_ns | 64 | same |
| 16 | rule_id | 32 | config_idx |
| 20 | generation | 16 | padding |
| 22 | flags (shadow, tenant/route) | 16 | padding |

v2 rule, 32 bytes: rate_milli_per_s (64), burst_milli (64), cost_milli (32), generation (16), flags (16), route_id (32), tenant_id (32).

## 5. Check order

1. No rule for the tenant: allow, count NO_RULE.
2. Refill the tenant bucket and the route bucket. A route with no rule has no route bucket; only the tenant is checked.
3. Tenant bucket short: deny TENANT_LIMIT.
4. Route bucket short: deny ROUTE_LIMIT.
5. Otherwise charge both buckets and allow.
6. Shadow rule: steps 3 and 4 count the reason but allow.

On deny, nothing is charged. `Retry-After` = ceil(max(wait of each short bucket) / 1 s).

## 6. Open items

- Missing rule: allow (fail open) or deny? Fail open today; SRE owns the decision.
- After a node joins, the other nodes keep the old share until the membership update arrives (up to 2 s); the fleet can over-admit by one share for that time.
- `Retry-After` in whole seconds hides sub-second waits; a millisecond header is non-standard.
