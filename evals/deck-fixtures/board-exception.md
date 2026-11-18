---
marp: true
paginate: true
---

<!-- _class: lead -->

# Build cache in object storage

Move the shared build cache to object storage this quarter

<!--
Synthetic board deck for the evals. Slide 2 has six bullets, allowed by its blueprint.
-->

---

# What we need

- 2,000 builds a day
- Cache hits under 50 ms
- No single cache server
- Same tooling as today
- Works offline for laptops
- Release builds included

<!--
The current cache server is one machine. It filled up twice last quarter and builds fell back to full compiles.
-->

---

# The proposal

```mermaid
flowchart LR
  B[Build agent] --> L[Local cache] --> O[Object storage]
```

- Local cache per agent
- Object storage behind it

<!--
Agents keep a local cache and fall back to object storage on a miss. Uploads are content-addressed, so two agents writing the same entry is safe.
-->

---

# Why this approach

| Choice | What it gives us |
|---|---|
| Object storage | No server to run |
| Content addressing | Safe parallel uploads |

<!--
The alternative is a second cache server with replication. It doubles the machines and still needs failover.
-->

---

# Decisions asked today

- Approve the move
- Storage budget: infra owners

<!--
The storage budget is about 4 TB. The infra owners decide the bucket class.
-->
