-- Device records (issues #5, #28): customers never log in. The customer's browser keeps a random
-- device id (UUID, localStorage) and sends it as the X-Device-Id header; each order remembers it.
-- It lets a phone see its own order history and receipts, and keeps the "has my table paid?" ticket
-- bound to the phone's own order instead of to the table.
alter table orders add column if not exists device_id uuid;
create index if not exists orders_device on orders (device_id, created_at desc) where device_id is not null;
