---
marp: true
paginate: true
---

<!-- _class: lead -->

# Request path

---

# A request crosses three stages

```
client --request--> queue --> scheduler --grant--> worker
                    bounded   one per shard        pool of 8
```

| Stage | Holds | Limit |
|---|---|---|
| queue | Pending requests | QUEUE_DEPTH_MAX_ENTRIES |
| scheduler | One grant per shard | SCHEDULER_GRANT_TIMEOUT_US |
| worker | Running requests | 8 |

<!-- The chain and the table are the content; the notes carry the narration. -->

---

# Draining a shard

```
t0   the operator marks shard 3 as draining
t1   the scheduler stops granting to shard 3
t2   the last running request on shard 3 completes
t3   shard 3 reports empty      -> safe to move
```

<!-- A timeline becomes a Time | Event table. -->

---

# Open points

- Queue depth per shard or global
- Grant timeout default

<!-- Decisions for the next review. -->
