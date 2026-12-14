---
marp: true
paginate: true
---

<!-- _class: lead -->

# Build cache in object storage

Move the shared build cache to object storage

<!--
Synthetic board deck for the evals. It breaks the board recipe on purpose.
-->

---

# Background

The shared build cache runs on one server today, and it filled up twice last quarter, which made builds fall back to full compiles.

<!--
This slide is a paragraph, which a board deck should not have.
-->

---

# What we need

- 2,000 builds a day
- Cache hits under 50 ms
- No single cache server anywhere in the build path, including the fallback path used by release builds
- Works for every team
- Same tooling as today

<!--
Five bullets, and one of them is a sentence.
-->

---

# The proposal

- Local cache per agent
- Object storage behind it

<!--
Agents keep a local cache and fall back to object storage on a miss.
-->

---

# Options

| Option | Machines | Failover | Cost | Team |
|---|---|---|---|---|
| Object storage | 0 | Built in | Low | Infra |
| Two servers | 2 | Manual | Medium | Build |
| Three servers | 3 | Manual | High | Build |
| One bigger server | 1 | None | Medium | Build |
| Status quo | 1 | None | Low | Build |

<!--
This table is too big for a board, with five rows and five columns.
-->

---

# Risks

- Network outage
- Upload races

<!--
Uploads are content-addressed, so two agents writing the same entry is safe.
-->

---

# Decisions asked today

- Approve the move

<!--
The infra owners decide the bucket class and the storage budget.
-->
