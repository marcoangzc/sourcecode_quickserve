-- Issue #39: remember replaced table QR tokens, so an old table link can say why it stopped working
-- (the table was paid, or staff replaced the QR) and lead the phone that ordered to its receipt.
create table if not exists old_qr (
  token      char(32)    primary key,
  table_id   int         not null references dining_table(table_id),
  reason     text        not null check (reason in ('Paid', 'Replaced')),
  txn_id     int         references transaction(txn_id),
  retired_at timestamptz not null default now()
);
