-- Joining while paying is undone when that payment is voided (decision D57).
-- member.joined_txn_id = the payment the customer joined in (null for members registered by staff).
-- A member whose joining payment was voided is Inactive and can join again (same row is reused).
-- Idempotent: safe to run more than once.
alter table member add column if not exists joined_txn_id int references transaction(txn_id);
