---
marp: true
paginate: true
---

<!-- _class: lead -->

# Quota service v2

---

# How we built v2

| Part | Origin |
|---|---|
| Buckets | Forked from tbucket and adapted |
| Reload | Copy-pasted from tbucket, timers stripped out |
| Tracing | Not taken: we opt out of it |

<!--
This slide tells the story of the derivation, which the room should never hear.
-->

---

# Open points

| Open point | Who decides |
|---|---|
| Shadow mode default | SRE |

<!--
One open point for SRE: whether new rules start in shadow mode.
-->
