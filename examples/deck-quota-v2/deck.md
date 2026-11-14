---
marp: true
theme: default
paginate: true
size: 16:9
style: |
  section { font-size: 24px; padding: 50px 60px; justify-content: flex-start; }
  h1 { font-size: 34px; color: #1f3864; margin-bottom: 18px; }
  section.lead, section.divider { justify-content: center; }
  section.lead h1, section.divider h1 { font-size: 44px; border-bottom: 4px solid #1f3864; padding-bottom: 10px; }
  table { font-size: 20px; }
  pre { font-size: 18px; }
  img { max-height: 420px; display: block; margin: 0 auto; }
  .small, .small table { font-size: 18px; }
  .tiny, .tiny table { font-size: 16px; }
  .tiny th, .tiny td { padding: 3px 8px; }
  .cols { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 28px; }
  .cols table { width: 100%; }
  .note { color: #555; font-size: 0.85em; }
---

<!-- _class: lead -->
<!-- _paginate: false -->

# Quota service v2

Tenant and route limits for the gateway fleet, built on the tbucket rate-limit library

<!--
I lead the gateway team and maintain tbucket. Twenty minutes: what v2 does, which tbucket behaviour you can rely on while reviewing it, and where v2 behaves differently. One decision at the end: what happens when a tenant has no rule.
-->

---

# tbucket in one slide

<div class="small">

| Feature | What it does | Value |
|---|---|---|
| Bucket per key | One token bucket per string key | 24 bytes of state |
| Lazy refill | No timers: on each take, add rate x elapsed, cap at burst | Refill cost only on use |
| Fixed point | Tokens in milli-tokens, time from the monotonic clock in ns; refill rounds down | Integer maths, never refills early |
| take(key, n) | Takes n tokens or denies; a deny returns the wait until n are there | Requests that cost more than one token |
| Reload | Swaps the whole config table at once, rebuilds every bucket full | Config changes at run time |
| Idle eviction | Least-recently-used buckets idle for over twice their fill time (burst / rate) are dropped | Bounded memory |

</div>

An evicted bucket comes back full, which is correct: it would have refilled while idle.

<!--
Lazy refill with one number: rate 2 per second, last take 0.5 s ago with 2 tokens left, so the next take sees 3. The words bucket, take, wait and reload mean these tbucket behaviours from here on.
-->

---

# v2 features and the tbucket features they build on

<div class="small">

| v2 feature | tbucket feature it builds on | New in v2 |
|---|---|---|
| Tenant limit | Bucket per key, lazy refill, fixed point | Key is the tenant; rate and burst are the node's share |
| Route limit inside the tenant | Bucket per key | Two buckets per request, charged together or not at all |
| Request cost | take(key, n) | Cost comes from the route rule |
| Retry-After header | Wait returned on deny | Longest wait of the buckets short of the cost, rounded up to seconds |
| Rule changes at run time | Atomic table swap | Generation per rule; unchanged rules keep their bucket state |
| Deny reason | Allow or deny | TENANT_LIMIT, ROUTE_LIMIT; no rule counts NO_RULE and allows |
| Bounded memory | Idle eviction | Same rule for both bucket kinds |
| Fleet share | None | Rule divided by the number of live nodes, recomputed when a node joins or leaves |
| Shadow mode | None | Reasons counted, nothing denied |

</div>

<!--
Read the third column: it is everything v2 adds. The largest parts are the fleet share, shadow mode, charging two buckets together, and the generation on reload. Where a row's third column is short, tbucket's behaviour carries over as the ingest team knows it.
-->

---

# Terms side by side

<div class="small">

| v2 term | tbucket counterpart | Where | Size | What it tells you |
|---|---|---|---|---|
| Rule | Config entry, plus cost, shadow flag, tenant and route ids | Rule table on each node | 32 B | Rate, burst, cost, shadow or enforced |
| Tenant bucket | Bucket | Node memory, one per tenant | 24 B | Tokens left for the tenant on this node |
| Route bucket | Bucket | Node memory, one per tenant and route | 24 B | Tokens left for that route |
| Share | None | Each node | Rule / live nodes | Part of the fleet rate and burst this node enforces |
| Generation | None | Rule and bucket | 16 bits | Which rule version the bucket state belongs to |
| Decision | Result of take, plus a reason | Per request | Reason and wait | Allow or deny, why, and when to retry |

</div>

<!--
Share and generation are the two terms with no counterpart. A share is the rule divided by the number of live nodes: with four nodes, each enforces a quarter of the rate and a quarter of the burst.
-->

---

# Bucket state, field by field

| Offset | Field | Bits | In tbucket |
|---|---|---|---|
| 0 | tokens_milli | 64 | Same |
| 8 | last_refill_ns | 64 | Same |
| 16 | rule_id | 32 | config_idx |
| 20 | generation | 16 | Padding |
| 22 | flags: shadow, tenant or route | 16 | Padding |

24 bytes, the same size as a tbucket bucket. Refill and take read the first 20 bytes the same way.

<!--
Generation and flags sit where tbucket has 4 bytes of padding, so a million buckets still take 24 MB of bucket state; keys and LRU links come on top, as in tbucket. A bucket whose generation differs from its rule's is rebuilt full on the next request.
-->

---

# A request through v2

```mermaid
flowchart LR
  B[Tenant rule?] -- no --> N[Allow, NO_RULE]
  B -- yes --> D[Tenant has cost?]
  D -- no --> T[TENANT_LIMIT]
  D -- yes --> E[Route has cost?]
  E -- no --> R[ROUTE_LIMIT]
  E -- yes --> F[Charge both, allow]
```

Both buckets are refilled first. Has cost: the bucket then holds at least the request's cost. A deny charges nothing. A route with no rule has no route bucket, so its check always passes and only the tenant is charged. A shadow rule counts the reason and allows.

<!--
This is the order we ask you to review. The tenant check comes first, so the tenant sees the tenant reason when both are short. Nothing is charged until both checks pass. Retry-After is the longest wait of the buckets that were short, rounded up to whole seconds.
-->

---

# Running example on one node

Tenant acme: 8 tokens per s, burst 16 across the fleet. Each route: 4 per s, burst 8. Four nodes, so this node enforces tenant 2 per s, burst 4, and route 1 per s, burst 2. Every request costs 2 tokens.

| t | Request | Tenant after refill | Route after refill | Decision | Retry-After |
|---|---|---|---|---|---|
| 0.0 s | POST /upload | 4.0 | 2.0 | Allow | None |
| 0.5 s | POST /upload | 3.0 | 0.5 | ROUTE_LIMIT, wait 1.5 s | 2 s |
| 0.6 s | GET /files | 3.2 | 2.0 | Allow | None |

<!--
At 0.5 s the tenant has 3 tokens but the upload route has only half a token, so the request is denied on the route and the tenant keeps its 3. At 0.6 s the tenant has 3.2 after refill and the files route is full, so the request goes through.
-->

---

# Two behaviours that differ from tbucket

<div class="small">

| Behaviour | tbucket | v2 | In the example |
|---|---|---|---|
| Charging two buckets | Each take charges its own bucket at once | Both checked first, then both charged or none | One take per bucket, tenant first, would cut the tenant from 3.0 to 1.0 at 0.5 s and deny GET /files at 0.6 s with TENANT_LIMIT |
| Rule change | Every bucket rebuilt full | Buckets of unchanged rules keep their tokens; changed rules start full | After a reload at 0.55 s that leaves acme's rules unchanged, GET /files at 0.6 s sees 3.2 tokens, not 4.0 |

</div>

<!--
These are the two places where tbucket intuition misleads. Charging one bucket at a time lets a deny on a narrow route drain the tenant's budget for its other routes. Rebuilding every bucket on reload would hand every tenant a fresh burst whenever anyone edits a rule.
-->

---

# Open points and decisions for today

| Open point | Why it matters | Owner |
|---|---|---|
| No rule for a tenant: allow or deny | Allow keeps new tenants working; deny protects the backends but needs a new reason code and a fixed Retry-After, since there is no bucket to compute one from | SRE, today |
| Share lags a node join by up to 2 s | From 4 to 5 nodes the old nodes stay at a quarter while the new one runs at a fifth: 1.2 times the rate, plus the new node's full burst share, about 6.4 extra tokens for acme | Gateway |
| Retry-After in whole seconds | A 1.5 s wait is sent as 2 s; a millisecond header is non-standard | Gateway |

<!--
The decision we ask today is the first row; SRE owns it. Today a tenant with no rule is allowed and counted as NO_RULE, and we propose to keep that with an alert on the count. The other two have owners and come back at the next review.
-->

---

<!-- _class: divider backup -->
<!-- _paginate: false -->

# Backup

---

# Backup: fixed-point refill

```text
gained_milli = (now_ns - last_refill_ns) * rate_milli_per_s / 1_000_000_000   (integer division)
tokens_milli = min(burst_milli, tokens_milli + gained_milli)
```

Tenant at 0.6 s: 600,000,000 - 500,000,000 = 100,000,000 ns since the 0.5 s refill; at 2,000 milli-tokens per s that gains 200, so 3,000 becomes 3,200.

<!--
Integer division rounds down, so a bucket never gains a token early. The 64-bit product overflows after 53 days at this node's 2,000 milli-tokens per s, and after 13 days at the fleet rate of 8,000. Idle eviction drops a bucket long before that, after twice its fill time.
-->
