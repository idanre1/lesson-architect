---
marp: true
paginate: true
---

<!-- _class: lead -->

# Quota service v2

---

# Reload

| Step | What happens |
|---|---|
| 1 | Project Falcon pushes the rule table (see QS-140) |
| 2 | tbucket.c swaps the table |

<!--
The reload path; the presenter walks the two steps and the timing of each.
-->

---

# Open points

| Open point | Who decides |
|---|---|
| Reload interval | Gateway team |

<!--
One open point, owned by the gateway team, back at the next review.
-->
