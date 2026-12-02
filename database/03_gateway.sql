-- Real payment gateway (Billplz sandbox): one row per checkout the customer started.
-- The gateway's callback only carries its own bill fields, so we keep what the bill was for here.
-- status: open → paid (transaction recorded) | failed (declined/cancelled) | needs_review (the gateway
-- says PAID but we could not record it, e.g. the cashier already took payment – staff must refund or fix)
--   → resolved (staff refunded it in the gateway dashboard or settled it another way, with a note).
create table if not exists gateway_checkout (
  ref           text primary key,                 -- the gateway's bill id
  gateway       text not null,                    -- 'billplz'
  payload       jsonb not null,                   -- table_id, table_token, voucher, phone, join, method, amount, orders
  status        text not null default 'open' check (status in ('open', 'paid', 'failed', 'needs_review', 'resolved')),
  receipt_token text,                              -- our transaction's receipt once recorded
  note          text,                              -- why it needs review
  resolution    text,                              -- what staff did ("Refunded RM41.28 in Billplz")
  resolved_by   int references staff(staff_id),
  resolved_at   timestamptz,
  created_at    timestamptz not null default now(),
  updated_at    timestamptz not null default now()
);
create index if not exists gateway_checkout_review on gateway_checkout (status) where status = 'needs_review';
-- Like the other tables on Supabase: no access through Supabase's public REST API (the backend connects directly).
alter table gateway_checkout enable row level security;
