# Load test (NFR-04) – 2026-12-02

NFR-04: 10 staff users and 30 tables in use at the same time, and 300 orders a day.
Script: `backend/loadtest/load_test.py` (Python, httpx). Every staff page and table phone polls every 5 s like the
React pages (page data + new-order banner + low-stock badge for staff; table orders + waiter call for phones).

## Runs
- **Full (local, writes data):** fresh seed + T16–T30 added (30 tables). 30 tables order until 300 orders are sent
  (about 30 times the average rate of 300 a day); a cashier confirms, the kitchen serves, the counter takes cash.
  10 staff screens + 30 phones open the whole time. Backend started like Render: one Uvicorn worker, pool 5 + 5.
  `python loadtest/load_test.py full --base http://localhost:8000 --db postgresql://…/quickserve`
  Never run this mode against production.
- **Read only (live, Render free plan + Supabase):** same 10 staff screens + 30 phones for 3 minutes, no writes.
  `python loadtest/load_test.py readonly --base https://quickserve-api-z3pz.onrender.com --tokens tokens.txt --minutes 3`
  (tokens.txt: one active table QR token per line; 15 live tables, each used by two phones.)

## Results
| Measure | Full (local) | Live (read only) |
|---|---|---|
| Orders | 300 sent in 8.9 min; 300 confirmed, served, paid | – |
| Requests | 11,289 | 2,337 |
| Errors | 0 | 0 |
| Response p50 / p95 / max | 0.008 / 0.027 / 0.54 s | 0.72 / 1.41 / 6.0 s |
| Same requests with no load | – | 0.56–0.87 s (network distance) |
| New order seen on a cashier screen | 0.48 s typical, 1.96 s max | – |
| Daily sales report, 300 orders | 0.01 s | – |
| First request after sleeping | – | 64.7 s (free plan) |

Live times under load are almost the same as with no load, so 40 devices do not slow the server; the time is network
(test machine → Singapore → database). Raw numbers: `backend/loadtest/result_local.json`, `result_live.json`.

## Found and fixed
The first full run showed `GET /api/transactions/today` (cashier's Payments page, polled every 5 s) at 0.7–2.1 s with
~300 bills: ~8 queries per bill and a receipt-number query over the whole transaction table. The fix in `backend/app/services/payment_service.py` (`today_list` and `receipt_no_map`) loads the details
once for the list and numbers only the days asked for: identical output on 297 bills, 1.17 s → 0.03 s
(0.035 s p50 in the second run).

## Decisions
FPX stays out (Stripe test account offers card and GrabPay). Render stays on the free plan: open the system a few
minutes before use so the first request does not wait about a minute.
