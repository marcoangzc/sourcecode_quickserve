"""NFR-04 load test: 10 staff screens and 30 table phones at the same time, and 300 orders.

Two modes:
  full      Whole service on a LOCAL backend (writes data): 30 tables keep ordering until 300 orders are sent;
            cashiers confirm, the kitchen serves, the counter takes payment, every screen polls every 5 s
            exactly like the React pages. Needs DATABASE_URL of that local database (to read new table QR tokens
            after each payment and to top up stock). Never point this mode at production.
  readonly  Only the polling traffic of 10 staff screens and 30 customer phones (no writes). Safe against the
            live backend; table tokens are passed in a file.

Usage:
  python loadtest/load_test.py full --base http://localhost:8000 --db postgresql://postgres:postgres@localhost:5432/quickserve
  python loadtest/load_test.py readonly --base https://<api> --tokens tokens.txt --minutes 3
"""
import argparse, asyncio, json, random, statistics, sys, time
from collections import defaultdict

import httpx

PW = "Demo@1234"
STAFF = [("aina", "orders"), ("kumar", "orders"), ("aina", "tables"), ("kumar", "tables"), ("aina", "queue"),
         ("kumar", "payments"), ("meiling", "home"), ("meiling", "tables"), ("kitchen", "kitchen"), ("kitchen", "kitchen")]
PAGE = {"orders": [("GET", "/api/orders", {"status": "Pending"}), ("GET", "/api/orders", {"status": "Confirmed"})],
        "tables": [("GET", "/api/tables/status", None)], "queue": [("GET", "/api/queue", None)],
        "payments": [("GET", "/api/transactions/today", None)], "home": [("GET", "/api/home/summary", None)],
        "kitchen": [("GET", "/api/kitchen/orders", None)]}

lat = defaultdict(list)      # endpoint -> seconds
errors = defaultdict(int)    # endpoint -> count
stop = False


def key(method, path):
    parts = path.split("/")      # /api/orders/42/confirm -> /api/orders/{id}/confirm
    return f"{method} " + "/".join("{id}" if x.isdigit() else x for x in parts)


async def call(c, method, path, params=None, body=None, token=None, ok=(200, 201)):
    h = {"Authorization": f"Bearer {token}"} if token else {}
    t = time.perf_counter()
    try:
        r = await c.request(method, path, params=params, json=body, headers=h)
    except Exception:  # noqa: BLE001
        errors[key(method, path)] += 1
        return None
    lat[key(method, path)].append(time.perf_counter() - t)
    if r.status_code not in ok:
        errors[key(method, path) + f" {r.status_code}"] += 1
        return None
    return r.json() if r.content else {}


async def login(c, who):
    r = await c.post("/api/auth/login", json={"login_id": who, "password": PW})
    r.raise_for_status()
    return r.json()["access_token"]


async def staff_screen(c, who, page, seen=None):
    tok = await login(c, who)
    await asyncio.sleep(random.random() * 5)
    while not stop:
        for m, p, q in PAGE[page]:
            d = await call(c, m, p, q, token=tok)
            if seen is not None and d and p == "/api/orders" and q["status"] == "Pending":
                now = time.time()
                for o in d.get("orders", []):
                    seen.setdefault(o["order_id"], now)
        if page != "kitchen":    # every staff page also polls the new-order banner and the low-stock badge
            await call(c, "GET", "/api/orders", {"status": "Pending"}, token=tok)
            await call(c, "GET", "/api/alerts/low-stock", token=tok)
        await asyncio.sleep(5)


async def customer_phone(c, get_token):
    await asyncio.sleep(random.random() * 5)
    while not stop:
        tok = get_token()
        await call(c, "GET", "/api/public/table-orders", {"table_token": tok}, ok=(200, 410))
        await call(c, "GET", "/api/public/service-requests", {"table_token": tok}, ok=(200, 410))
        await asyncio.sleep(5)


# ---------------------------------------------------------------- full mode
async def full(a):
    global stop
    import psycopg
    db = psycopg.connect(a.db, autocommit=True)
    def q(s, *p):
        cur = db.execute(s, p)
        return cur.fetchall() if cur.description else []
    q("update ingredient set current_stock = 1000000")          # stock never runs out during the test
    q("update menu_item set is_available = true where status = 'Active'")
    tables = q("select table_id, label from dining_table where status = 'Active' order by table_id")[:30]
    assert len(tables) >= 30, "need 30 active tables: add T16 to T30 first (see --add-tables)"
    tok = {tid: q("select qr_token from dining_table where table_id = %s", tid)[0][0] for tid, _ in tables}
    items = [r[0] for r in q("select item_id from menu_item where status = 'Active' and is_available")]
    sent, created_at, seen = [0], {}, {}
    limits = httpx.Limits(max_connections=200, max_keepalive_connections=200)
    async with httpx.AsyncClient(base_url=a.base, timeout=30, limits=limits) as c:
        cashier = await login(c, "aina"); kitchen = await login(c, "kitchen")
        t0 = time.time()

        async def table(tid):
            await asyncio.sleep(random.random() * a.gap)
            while not stop and sent[0] < a.orders:
                sent[0] += 1
                lines = [{"item_id": i, "quantity": random.randint(1, 3)} for i in random.sample(items, random.randint(1, 3))]
                await call(c, "GET", "/api/public/menu", {"table_token": tok[tid]})
                r = await call(c, "POST", "/api/public/orders", body={"table_token": tok[tid], "payment_method": "Cash", "items": lines})
                if r:
                    created_at[r["order"]["order_id"]] = time.time()
                await asyncio.sleep(a.gap * (0.5 + random.random()))

        async def confirmer():
            while not stop:
                d = await call(c, "GET", "/api/orders", {"status": "Pending"}, token=cashier)
                for o in (d or {}).get("orders", []):
                    await call(c, "POST", f"/api/orders/{o['order_id']}/confirm", token=cashier, ok=(200, 409))
                await asyncio.sleep(2)

        async def kitchen_worker():
            while not stop:
                d = await call(c, "GET", "/api/kitchen/orders", token=kitchen)
                for o in (d or {}).get("orders", []):
                    for oid in [o["order_id"]]:
                        await call(c, "POST", f"/api/orders/{oid}/serve", token=kitchen, ok=(200, 409))
                await asyncio.sleep(3)

        async def counter():
            while not stop:
                d = await call(c, "GET", "/api/tables/status", token=cashier)
                for t in [t for g in (d or {}).get("areas", []) for t in g.get("tables", [])] if d else []:
                    if t.get("status") == "Awaiting payment" and random.random() < 0.5:
                        r = await call(c, "POST", "/api/payments/cash", body={"table_id": t["table_id"], "cash_tendered": "500.00"},
                                       token=cashier, ok=(200, 201, 409))
                        if r is not None:   # the table gets a new QR token after payment: the next party scans it
                            tok[t["table_id"]] = q("select qr_token from dining_table where table_id = %s", t["table_id"])[0][0]
                await asyncio.sleep(4)

        bg = [asyncio.create_task(staff_screen(c, w, p, seen if p == "orders" else None)) for w, p in STAFF]
        bg += [asyncio.create_task(customer_phone(c, (lambda tid=tid: tok[tid]))) for tid, _ in tables]
        bg += [asyncio.create_task(confirmer()), asyncio.create_task(kitchen_worker()), asyncio.create_task(counter())]
        await asyncio.gather(*[table(tid) for tid, _ in tables])
        await asyncio.sleep(15)          # let the last orders be confirmed, served and paid
        stop = True
        await asyncio.gather(*bg, return_exceptions=True)
        took = time.time() - t0
        # NFR-03: the daily sales report over the day's orders
        owner = await login(c, "meiling")
        today = time.strftime("%Y-%m-%d")
        rt = []
        for _ in range(5):
            t = time.perf_counter(); r = await c.get("/api/reports/daily-sales", params={"from": today, "to": today},
                                                  headers={"Authorization": f"Bearer {owner}"}); rt.append(time.perf_counter() - t)
        delays = [seen[o] - created_at[o] for o in created_at if o in seen]
    counts = q("""select count(*) filter (where status in ('Pending','Confirmed','Served')),
                         (select count(*) from orders), (select count(*) from transaction) from orders""")[0]
    return {"mode": "full", "orders_sent": sent[0], "orders_in_db": counts[1], "transactions": counts[2],
            "minutes": round(took / 60, 1), "report_s": [round(x, 3) for x in rt], "report_status": r.status_code,
            "new_order_visible_s": summary(delays)}


# ---------------------------------------------------------------- readonly mode
async def readonly(a):
    global stop
    toks = [l.strip() for l in open(a.tokens) if l.strip()][:30]
    async with httpx.AsyncClient(base_url=a.base, timeout=60) as c:
        t = time.perf_counter(); await c.get("/api/public/menu", params={"table_token": toks[0]}); first = time.perf_counter() - t
        lat.clear()
        bg = [asyncio.create_task(staff_screen(c, w, p)) for w, p in STAFF]
        bg += [asyncio.create_task(customer_phone(c, (lambda t=t: t))) for t in toks]
        menu = [asyncio.create_task(menu_loader(c, t)) for t in toks]
        await asyncio.sleep(a.minutes * 60)
        stop = True
        await asyncio.gather(*bg, *menu, return_exceptions=True)
    return {"mode": "readonly", "first_request_s": round(first, 2), "minutes": a.minutes, "phones": len(toks), "staff": len(STAFF)}


async def menu_loader(c, tok):        # a new party scans the QR code about once a minute per table
    while not stop:
        await asyncio.sleep(random.uniform(30, 90))
        if not stop:
            await call(c, "GET", "/api/public/menu", {"table_token": tok})


def summary(xs):
    if not xs:
        return {}
    xs = sorted(xs)
    pct = lambda p: xs[min(len(xs) - 1, int(p * len(xs)))]
    return {"n": len(xs), "p50": round(statistics.median(xs), 3), "p95": round(pct(0.95), 3), "p99": round(pct(0.99), 3), "max": round(xs[-1], 3)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["full", "readonly"])
    ap.add_argument("--base", required=True)
    ap.add_argument("--db")
    ap.add_argument("--tokens")
    ap.add_argument("--orders", type=int, default=300)
    ap.add_argument("--gap", type=float, default=45, help="average seconds between orders of one table (full mode)")
    ap.add_argument("--minutes", type=float, default=3)
    ap.add_argument("--out", default="loadtest/result.json")
    a = ap.parse_args()
    head = asyncio.run(full(a) if a.mode == "full" else readonly(a))
    total = sum(len(v) for v in lat.values())
    head.update({"requests": total, "errors": dict(errors), "error_count": sum(errors.values()),
                 "endpoints": {k: summary(v) for k, v in sorted(lat.items())},
                 "all": summary([x for v in lat.values() for x in v])})
    json.dump(head, open(a.out, "w"), indent=1)
    print(json.dumps({k: v for k, v in head.items() if k != "endpoints"}, indent=1))
    for k, v in head["endpoints"].items():
        print(f"{k:48s} n={v['n']:5d} p50={v['p50']:.3f} p95={v['p95']:.3f} max={v['max']:.3f}")


if __name__ == "__main__":
    sys.exit(main())
