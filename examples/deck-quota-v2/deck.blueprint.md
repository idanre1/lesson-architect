# Blueprint: Quota service v2

Working notes for the deck. The audience never sees this file. Edit it in place, so the user can diff changes.

Source: source-fit-gap.md sha256=24f6fcc2e11fbbbe
Purpose: migrate
Reviews: blueprint, then draft
Slide budget: 9

## How the deck should read

- The deck presents quota service v2. tbucket appears as the library whose features v2 builds on, described by what each feature does.
- Organised by v2 feature, with one central table: v2 feature, the tbucket feature it builds on, what is new in v2.
- The room is gateway engineers. They know rate limiting; they need tbucket's behaviour and the places where v2 behaves differently.
- No effort or schedule talk, no list of tbucket parts v2 does not use, nothing about how v2 was derived.
- Every number on a slide comes from the running example, recomputed by `check_numbers.py`.

## Must not say

- /QS-\d+/ -- internal ticket ids
- tbucket.c -- file names; describe the feature instead
- tb_reload -- function names; describe the feature instead
- small change -- effort class from the fit-gap, not for this room
- glue -- effort class from the fit-gap
- /\bgaps?\b/ -- fit-gap language; say "new in v2"

## Brief

- **Presenter:** the platform-gateway lead, who also maintains tbucket.
- **Length and output:** 20 minutes; 9 main slides, 1 backup; Marp and PowerPoint; template: none.
- **In scope:** v2 features, terms, the bucket format, the check order, the running example, open points.
- **Out of scope:** the config service, the 429 response body, rollout.

| Audience group | Knows | Lacks | Leaves with | Asked of them |
|---|---|---|---|---|
| Gateway engineers | HTTP, token buckets in general | tbucket's refill, fixed point and reload behaviour | which tbucket behaviour v2 builds on and which is new | review the check order and the format |
| Ingest team (tbucket users) | tbucket | v2 terms and the fleet share | how v2 terms map to tbucket's | confirm the reload behaviour |
| SRE | gateway operations | what a deny means and when the fleet over-admits | reason codes, the over-admit window in tokens | decide fail-open on a missing rule (SRE owns it, per the source) |

## Question the talk works on

How does v2 enforce tenant and route limits across a fleet, and which tbucket behaviour can the room rely on while reviewing it?

## What the room should leave with

1. The v2 features and, for each, the tbucket feature it builds on and what is new.
2. The v2 terms and their tbucket counterparts.
3. The v2 bucket state layout, field by field.
4. The check order, and why a deny charges nothing.
5. The open points and who decides them.

## Running example

Tenant acme: 8 tokens/s, burst 16 across the fleet; routes `POST /upload` and `GET /files`: 4 tokens/s, burst 8 each. Four nodes, so each node enforces 2/s burst 4 for the tenant and 1/s burst 2 per route. Each request costs 2 tokens. On one node, all buckets full at t = 0:

| t | Request | Tenant after refill | Route after refill | Decision | Retry-After |
|---|---|---|---|---|---|
| 0.0 s | POST /upload | 4.0 | 2.0 | ALLOW | none |
| 0.5 s | POST /upload | 3.0 | 0.5 | ROUTE_LIMIT, wait 1.5 s | 2 |
| 0.6 s | GET /files | 3.2 | 2.0 | ALLOW | none |

With one `take()` per bucket, tenant first, the 0.5 s deny would still charge the tenant (3.0 to 1.0), and the 0.6 s request would be denied TENANT_LIMIT (1.2 tokens, wait 0.4 s). A reload at 0.55 s that leaves acme's rules unchanged: GET /files at 0.6 s sees 3.2 tokens; a full rebuild would show 4.0.

Other figures: a node join from 4 to 5 runs the fleet at 9.6 instead of 8 tokens/s for up to 2 s, and the new node starts with a 3.2-token burst share, so acme can get about 6.4 extra tokens (3 requests). The refill product overflows after 53 days at the 2,000 milli-tokens/s node share, 13 days at 8,000. A million buckets are 24 MB of bucket state. All checked with `check_numbers.py` (working area, not the deck).

## Slides

### Part 1: base and features (about 7 min)

1. **Title.**
   - Quota service v2: tenant and route limits for the gateway fleet.
   - Notes: presenter, scope, the one decision asked today.
   - Why main: opens the talk.
2. **tbucket in one slide.**
   - Table: feature, what it does, value. Rows: bucket per key, lazy refill, fixed point, take(n) with wait, reload, idle eviction.
   - Notes: explain lazy refill with one number; the names used later.
   - Why main: gateway engineers lack exactly this.
3. **v2 features and the tbucket features they build on.**
   - Three-column table, nine rows, "None" rows last.
   - Notes: the new work is fleet share, shadow mode, all-or-nothing charging, generations.
   - Why main: the central slide.
4. **Terms side by side.**
   - Table: v2 term, tbucket counterpart, where it lives, size, what it tells you.
   - Notes: "share" and "generation" have no counterpart.
   - Why main: without it the room translates in their heads.

### Part 2: how v2 works (about 9 min)

5. **Bucket state, field by field.**
   - Layout table with a tbucket column; same 24 bytes.
   - Notes: generation and flags sit where tbucket has padding.
   - Why main: reviewers asked to check the format.
6. **A request through v2.**
   - Mermaid flowchart of the check order, full width, left to right; one sentence under it for has cost, a route with no rule, and shadow rules.
   - Notes: a deny charges nothing; Retry-After is the max wait, rounded up.
   - Why main: the check order is asked of the room.
7. **Running example on one node.**
   - The table above, with the share line.
   - Notes: walk the three requests.
   - Why main: makes the share and the all-or-nothing rule concrete.
8. **Two behaviours that differ from tbucket.**
   - Table: behaviour, tbucket, v2, what it changes in the example. Rows: charging two buckets, reload.
   - Notes: the TENANT_LIMIT that one take() per bucket would cause.
   - Why main: these are where tbucket intuition misleads.

### Part 3: decisions (about 4 min)

9. **Open points and decisions for today.**
   - Table: point, why it matters, who decides. The deny option states what the client would get.
   - Notes: ask SRE for the fail-open decision.
   - Why main: the ask.

### Backup

- B1: Fixed-point refill: the integer formula and one worked value.

## Review log

- Persona and correctness review of the first full draft: terms used before explained (fill time, short, share), a reload figure and an over-admit figure stated loosely, the decider not traced to the source, an unreadable flowchart. Rules added: every figure on a slide comes from `check_numbers.py`; every decider is traced to the source; diagrams pass the build's label-size check.

## Checks before delivery

| Leave-with point | Slides |
|---|---|
| 1 | 3 |
| 2 | 2, 4 |
| 3 | 5 |
| 4 | 6, 7, 8 |
| 5 | 9 |

**Doubts to answer where they come up:**

| Doubt | Slide | Answer |
|---|---|---|
| Why not a shared counter in a store? | 3 | R4: no per-request traffic between nodes; the share costs one division per membership change. |
| Does an evicted bucket come back full? | 2 | Yes, and that is correct: it would have refilled while idle. |
| How much can the fleet over-admit? | 9 | For a 4 to 5 join, 1.2 times the rate for up to 2 s plus the new node's burst share: about 6.4 tokens for acme. |
| A route with no rule? | 6 | No route bucket; only the tenant is checked. |

**Decisions asked today:** fail open or closed on a missing rule (SRE).
