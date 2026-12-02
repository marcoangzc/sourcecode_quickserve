-- Issue #26: the customer chose "Pay at the counter". The cashier sees the table as
-- "Awaiting payment · at counter" until the table pays, its QR is replaced, the customer pays
-- online instead, or 30 minutes pass.
alter table dining_table add column if not exists pay_at_counter_since timestamptz;

-- Issue #40: what the customer already entered on the Pay page (member phone, voucher) is passed to the
-- cashier's payment panel, so the customer is not asked again. Cleared with pay_at_counter_since.
alter table dining_table add column if not exists pay_at_counter_phone varchar(20);
alter table dining_table add column if not exists pay_at_counter_voucher varchar(20);

-- The counter banner shows what the customer will pay: their voucher, member phone and, if they are
-- joining as a member on the Pay page, the name they gave (the membership fee is on the bill).
alter table dining_table add column if not exists pay_at_counter_join varchar(40);
