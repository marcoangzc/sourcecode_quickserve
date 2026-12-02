-- Voiding a payment puts its orders back on the table's bill (decision D56): orders.txn_id is cleared so
-- the table can be charged again correctly (right table, method, voucher) or the orders cancelled.
-- This table keeps which orders a voided payment covered, so the voided receipt still lists its lines
-- (records are never deleted, NFR-12). An order voided twice has two rows.
-- Idempotent: safe to run more than once.
create table if not exists voided_order (
  txn_id   int not null references transaction(txn_id),
  order_id int not null references orders(order_id),
  primary key (txn_id, order_id)
);
alter table voided_order enable row level security;
