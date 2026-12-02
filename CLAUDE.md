# QuickServe

Browser-based POS for small Malaysian restaurants. The owner is learning this codebase,
so when helping: explain the *why*, point to the exact file and function, and prefer
small changes they can follow.

## Background
Design docs (`SYSTEM_CONTEXT.md`, `API.md`, `DECISIONS.md`) are not in this repo; they are in the archive repo `marcoangzc/quickserve` under `docs/`. The live API docs are at `/docs` when the backend runs.

## Layout
- `backend/` FastAPI. Request flow: `app/routers/` (HTTP) → `app/services/` (business rules) → `app/repositories/` (SQL). Config in `app/core/config.py`, read from env vars.
- `frontend/` React + Bootstrap 5 (Vite). Pages in `src/pages/{owner,staff,customer}`, API calls in `src/api/`.
- `database/` `01_schema.sql`, `02_seed.sql`, then every `03_*.sql` in name order.

## Run and test
- Backend tests: `createdb quickserve_test` once, then `cd backend && pytest -q` (rebuilds the test DB from `database/`, clock frozen at 2026-11-19 12:00 MYT).
- Frontend build check: `cd frontend && npm ci && npm run build`.
- Full local run steps are in `README.md`.

## Rules
- Never commit `.env` files or real keys. Live secrets live in Render (backend) and Vercel (frontend) settings.
- Never put the Supabase service-role key in the frontend.
