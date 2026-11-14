"""Recompute the running example in deck.md: milli-tokens, lazy refill, local share of a 4-node fleet.

Run: python check_numbers.py   (standard library only)
"""
import math

NODES = 4
TENANT = dict(rate=8_000, burst=16_000)          # acme, fleet-wide, milli-tokens per s / milli-tokens
ROUTES = {"POST /upload": dict(rate=4_000, burst=8_000), "GET /files": dict(rate=4_000, burst=8_000)}
COST = 2_000
REQUESTS = [(0, "POST /upload"), (500, "POST /upload"), (600, "GET /files")]   # (ms, route)


def share(rule):
    return dict(rate=rule["rate"] // NODES, burst=rule["burst"] // NODES)


def refill(b, rule, now_ns):
    gained = (now_ns - b["t"]) * rule["rate"] // 1_000_000_000
    b["tok"], b["t"] = min(rule["burst"], b["tok"] + gained), now_ns


def wait_ms(b, rule):
    return 0 if b["tok"] >= COST else math.ceil((COST - b["tok"]) * 1000 / rule["rate"])


def run(two_phase):
    t = share(TENANT)
    rs = {k: share(v) for k, v in ROUTES.items()}
    tb = dict(tok=t["burst"], t=0)
    rbs = {k: dict(tok=v["burst"], t=0) for k, v in rs.items()}
    out = []
    for ms, route in REQUESTS:
        now, r, rb = ms * 1_000_000, rs[route], rbs[route]
        refill(tb, t, now); refill(rb, r, now)
        before = (tb["tok"], rb["tok"])
        ok_t, ok_r = tb["tok"] >= COST, rb["tok"] >= COST
        if two_phase:
            if ok_t and ok_r:
                tb["tok"] -= COST; rb["tok"] -= COST
        else:  # one take() per bucket, tenant first: the tenant is charged even if the route then denies
            if ok_t:
                tb["tok"] -= COST
                if ok_r:
                    rb["tok"] -= COST
        reason = "ALLOW" if ok_t and ok_r else ("TENANT_LIMIT" if not ok_t else "ROUTE_LIMIT")
        w = 0 if reason == "ALLOW" else max(wait_ms(tb, t), wait_ms(rb, r))
        out.append((ms, route, before, reason, w, math.ceil(w / 1000), (tb["tok"], rb["tok"])))
    return t, rs, out


for mode in (True, False):
    t, rs, rows = run(mode)
    print("v2 all-or-nothing" if mode else "one take() per bucket", "tenant share", t, "route share", rs["POST /upload"])
    for row in rows:
        print("  ", row)

# Reload at 0.55 s that leaves acme's rules unchanged: the next request (GET /files, 0.6 s) sees
# the kept state refilled; a full rebuild would show the full burst share instead.
t = share(TENANT)
b = dict(tok=3_000, t=500_000_000)             # state after the 0.5 s deny (all-or-nothing)
refill(b, t, 600_000_000)
print("reload kept: tenant at 0.6 s =", b["tok"], "| rebuilt full:", t["burst"])

# Node join 4 -> 5 nodes: for up to 2 s the four old nodes still enforce rate/4, the new node rate/5
# and starts with a full burst share.
R, B = TENANT["rate"], TENANT["burst"]
fleet = 4 * (R // 4) + R // 5
extra = (fleet - R) * 2 + B // 5
print("join: fleet rate", fleet, "vs", R, "| extra over 2 s incl. new burst share:", extra, "milli-tokens =",
      extra // COST, "requests of cost 2")

# Overflow of elapsed_ns * rate in int64.
for rate in (2_000, 8_000):
    print(f"overflow at {rate} milli-tokens/s after {(2**63 - 1) / rate / 1e9 / 86400:.1f} days")
print("1e6 buckets x 24 B =", 24 * 10**6, "bytes")
