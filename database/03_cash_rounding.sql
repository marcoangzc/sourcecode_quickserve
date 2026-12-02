-- Rounding: every bill total is rounded to the nearest 5 sen, whatever the payment method.
-- transaction.total is what was actually paid; rounding is the adjustment (−0.02 … +0.02).
-- Bill total before rounding = total − rounding.
-- Idempotent: safe to run more than once.
alter table transaction add column if not exists rounding numeric(4,2) not null default 0;
alter table transaction drop constraint if exists transaction_rounding_check;
alter table transaction add constraint transaction_rounding_check check (rounding between -0.02 and 0.02);
