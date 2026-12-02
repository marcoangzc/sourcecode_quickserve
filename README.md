# QuickServe

Browser-based point-of-sale for small Malaysian restaurants (TARUMT AMCS2194).
The design docs, mockup board, QA runs and handoff notes stay in the archive repo `marcoangzc/quickserve`.

| Folder | What |
|---|---|
| `backend/` | Python FastAPI – `routers/` (HTTP) → `services/` (business rules) → `repositories/` (SQL) |
| `frontend/` | React + Bootstrap 5 (Vite) |
| `database/` | `01_schema.sql`, `02_seed.sql`, then every `03_*.sql` addition in name order (`03_additions.sql`, `03_rewards.sql`) |

## Run it locally

You need Python 3.11+, Node 18+ and PostgreSQL (or a Supabase project).

```bash
# 1. database (local PostgreSQL)
createdb quickserve
database/reset_local.sh postgresql://postgres:postgres@localhost:5432/quickserve

# 2. backend
cd backend
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                                   # then edit DATABASE_URL / JWT_SECRET
uvicorn app.main:app --reload --port 8000              # API docs: http://localhost:8000/docs

# 3. frontend (new terminal)
cd frontend
npm install
cp .env.example .env
npm run dev                                            # http://localhost:5173
```

Demo accounts (password `Demo@1234`): `meiling` Owner · `aina`, `kumar` Cashier · `kitchen` Kitchen · `farah` inactive.

### Supabase
Run `database/01_schema.sql`, `02_seed.sql` and then every `03_*.sql` file in the Supabase SQL editor.
Put the **database connection string** in the backend's `DATABASE_URL` (Render environment variables).
Never put the service-role key in the React app.

## Tests

```bash
createdb quickserve_test          # once
cd backend && .venv/bin/pytest -q
```

The tests rebuild `quickserve_test` from the SQL files, freeze the clock at
2026-11-19 12:00 (Malaysia time) and roll back after every test.
Set `TEST_DATABASE_URL` to use another database.

## Build steps

All nine steps are built, ported 1:1 from the approved UI board (kept in the archive repo `marcoangzc/quickserve`).

1. Login, roles, layout and navigation ✅
2. Tables and QR ✅
3. Menu and photos ✅
4. QR ordering, staff confirmation and the kitchen view ✅
5. Stock deduction and waste ✅
6. Payment and e-receipt (members, vouchers, void) ✅
7. Walk-in queue ✅
8. Split bill ✅
9. Transactions and reports ✅

## Customer links

| Link | Page |
|---|---|
| `/t/<table token>` | table menu (printed table QR) |
| `/q` | walk-in queue (door QR); ticket page `/q/<token>` |
| `/r/<receipt token>` | e-receipt; split `/s/<split token>`, own share `/sr/<token>` |
| `/sandbox/checkout/<session>` | built-in test payment gateway (until a real gateway is chosen) |

## Render environment variables

`DATABASE_URL`, `JWT_SECRET`, `CORS_ORIGINS` (the Vercel URL), `PUBLIC_APP_URL` (the Vercel URL, used in QR and
receipt links), `PUBLIC_API_URL`, `STORAGE_BACKEND=supabase`, `SUPABASE_URL`, `SUPABASE_SERVICE_KEY`
(dish photos), `GATEWAY_WEBHOOK_SECRET`.
