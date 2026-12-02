-- =====================================================================
-- QuickServe – database schema (Supabase PostgreSQL)
-- Source: report Section 2.3.1 ERD (Figure 2.52) and class diagrams
--         (Figures 2.48–2.51). 19 tables.
-- Run in the Supabase SQL editor, then run 02_seed.sql.
--
-- Conventions
--   * Primary keys are identity integers unless the ERD gives a
--     composite key (recipe, order_item, split_claim).
--   * ENUMs from the ERD are written as TEXT + CHECK, so a value can be
--     added later with one ALTER instead of ALTER TYPE.
--   * Money is NUMERIC(8,2) (NFR-13). Stock is NUMERIC(10,2) in g, ml or
--     piece.
--   * Nothing that affects money or history is physically deleted:
--     staff, dishes, tables, members and vouchers have a status column
--     (FR-MN-04, FR-TB-04, FR-MB-04, NFR-12).
--   * Two columns are ADDED beyond the ERD in the report because NFR-10
--     needs a random token on every customer link (marked "ADDED"):
--       transaction.receipt_token  – e-receipt link
--       queue_ticket.token         – customer ticket page link
--     Update the ERD/class diagram in the report if you keep them.
-- =====================================================================

create extension if not exists pgcrypto;   -- gen_random_bytes, crypt()

-- random 32-character hex token = 128 bits (NFR-10)
create or replace function new_token() returns char(32)
language sql volatile as $$ select encode(gen_random_bytes(16), 'hex') $$;

-- ---------------------------------------------------------------------
-- Shared
-- ---------------------------------------------------------------------
create table staff (
  staff_id      int generated always as identity primary key,
  name          varchar(80)  not null,
  login_id      varchar(30)  not null unique,          -- "Staff ID" on screen
  password_hash varchar(100) not null,                 -- bcrypt only (NFR-08)
  role          text not null check (role in ('Owner','Cashier','Kitchen')),
  status        text not null default 'Active' check (status in ('Active','Inactive')),
  last_sign_in  timestamptz
);

create table settings (                                 -- always exactly one row
  setting_id          int primary key default 1 check (setting_id = 1),
  service_charge_rate numeric(4,2) not null default 0 check (service_charge_rate between 0 and 20),
  sst_rate            numeric(4,2) not null default 0 check (sst_rate between 0 and 20),
  party_limit         int check (party_limit is null or party_limit between 1 and 20), -- null = largest table
  hold_minutes        int not null default 5  check (hold_minutes between 1 and 30),
  closed_flag_minutes int not null default 20 check (closed_flag_minutes between 5 and 120),
  cashier_photos      boolean not null default true,
  photo_approval      boolean not null default false
);

-- ---------------------------------------------------------------------
-- Module 1 – Menu (Ang Zi Chen)
-- ---------------------------------------------------------------------
create table menu_category (
  category_id int generated always as identity primary key,
  name        varchar(40) not null unique
);

create table menu_item (
  item_id       int generated always as identity primary key,
  category_id   int not null references menu_category(category_id),
  name          varchar(80) not null unique,
  price         numeric(8,2) not null check (price > 0),
  description   varchar(200),
  photo_url     varchar(255),                            -- Supabase Storage public URL
  photo_status  text not null default 'None' check (photo_status in ('None','Pending','Live')),
  reward_points int check (reward_points is null or reward_points > 0), -- null = not a reward dish
  is_available  boolean not null default true,           -- false = "Sold out today", still listed
  status        text not null default 'Active' check (status in ('Active','Inactive'))
);

-- ---------------------------------------------------------------------
-- Module 2 – Ingredient inventory (Leong Zheng Yang)
-- ---------------------------------------------------------------------
create table ingredient (
  ingredient_id int generated always as identity primary key,
  name          varchar(60) not null unique,
  unit          text not null check (unit in ('g','ml','piece')),
  current_stock numeric(10,2) not null default 0 check (current_stock >= 0),
  min_level     numeric(10,2) not null default 0 check (min_level >= 0)   -- 0 = no low-stock alert
);

create table recipe (                                   -- associative entity MENU_ITEM >-< INGREDIENT
  item_id       int not null references menu_item(item_id),
  ingredient_id int not null references ingredient(ingredient_id),
  qty_used      numeric(8,2) not null check (qty_used > 0),               -- per serving
  primary key (item_id, ingredient_id)
);

create table stock_movement (
  movement_id   int generated always as identity primary key,
  ingredient_id int not null references ingredient(ingredient_id),
  staff_id      int not null references staff(staff_id),
  type          text not null check (type in ('StockIn','Usage','Restore','Waste','Adjust')),
  quantity      numeric(10,2) not null,   -- signed: + adds stock, - removes stock
  reason        varchar(100),             -- required for Waste and Adjust (checked in the service)
  created_at    timestamptz not null default now()
);
create index on stock_movement (ingredient_id, created_at desc);

-- ---------------------------------------------------------------------
-- Module 4 – Tables (Clement Ho Jun Hao)
-- ---------------------------------------------------------------------
create table dining_table (
  table_id int generated always as identity primary key,
  label    varchar(10) not null unique,
  capacity int not null check (capacity between 1 and 20),
  area     varchar(30) not null,
  qr_token char(32) not null unique default new_token(),  -- replaced after every payment
  status   text not null default 'Active' check (status in ('Active','Removed'))
);

-- ---------------------------------------------------------------------
-- Module 6 – Membership and vouchers (Leong Zheng Yang)
-- (created before transaction because transaction references them)
-- ---------------------------------------------------------------------
create table member (
  member_id int generated always as identity primary key,
  name      varchar(80) not null,
  phone     varchar(15) not null unique,      -- stored as digits only, e.g. 0123456789
  email     varchar(100),
  points    int not null default 0 check (points >= 0),
  status    text not null default 'Active' check (status in ('Active','Inactive')),
  joined_at date not null default current_date,
  constraint phone_my_mobile check (phone ~ '^01[0-9]{8,9}$')
);

create table voucher (
  voucher_id    int generated always as identity primary key,
  code          varchar(20) not null unique,  -- unique across active, inactive and expired
  discount_type text not null check (discount_type in ('Percent','Amount')),
  value         numeric(8,2) not null check (value > 0),
  min_bill      numeric(8,2) not null default 0 check (min_bill >= 0),
  start_date    date not null,
  end_date      date,                          -- null = "No end date"
  members_only  boolean not null default false,
  status        text not null default 'Active' check (status in ('Active','Inactive')),
  constraint end_after_start check (end_date is null or end_date >= start_date),
  constraint percent_max check (discount_type <> 'Percent' or value <= 100)
);

-- ---------------------------------------------------------------------
-- Module 5 – Payment and transaction (Ang Zi Chen)
-- ---------------------------------------------------------------------
create table transaction (
  txn_id         int generated always as identity primary key,
  member_id      int references member(member_id),
  voucher_id     int references voucher(voucher_id),
  staff_id       int references staff(staff_id),         -- null for online payments
  subtotal       numeric(8,2) not null check (subtotal >= 0),
  discount       numeric(8,2) not null default 0 check (discount >= 0),
  service_charge numeric(8,2) not null default 0,
  sst            numeric(8,2) not null default 0,
  total          numeric(8,2) not null check (total >= 0),
  method         text not null check (method in ('Card','EWallet','Cash')),
  cash_tendered  numeric(8,2),
  status         text not null default 'Paid' check (status in ('Paid','Refunded','Voided')),
  refund_amount  numeric(8,2) not null default 0 check (refund_amount >= 0),
  voided_by      int references staff(staff_id),
  reason         varchar(100),                           -- refund or void reason
  paid_at        timestamptz not null default now(),
  receipt_token  char(32) not null unique default new_token(),   -- ADDED (NFR-10)
  constraint refund_le_total check (refund_amount <= total),
  constraint cash_covers check (method <> 'Cash' or cash_tendered >= total)
);
create index on transaction (paid_at);

create table bill_split (
  split_id   int generated always as identity primary key,
  txn_id     int not null unique references transaction(txn_id),   -- 0..1 split per transaction
  token      char(32) not null unique default new_token(),
  expires_at timestamptz not null default now() + interval '24 hours',
  status     text not null default 'Open' check (status in ('Open','Completed'))
);

create table split_participant (
  participant_id int generated always as identity primary key,
  split_id       int not null references bill_split(split_id),
  name           varchar(40) not null,
  share_amount   numeric(8,2),                           -- set when the split is completed
  receipt_token  char(32) not null unique default new_token(),
  unique (split_id, name)                                -- names unique within a split
);

create table points_movement (
  movement_id int generated always as identity primary key,
  member_id   int not null references member(member_id),
  txn_id      int references transaction(txn_id),        -- null for Redeem and Adjust
  type        text not null check (type in ('Earn','Redeem','Adjust')),
  points      int not null,                              -- signed
  reason      varchar(100),                              -- required for Adjust
  created_at  timestamptz not null default now()
);

-- ---------------------------------------------------------------------
-- Module 3 – Orders (Clement Ho Jun Hao)
-- ---------------------------------------------------------------------
create table orders (
  order_id       int generated always as identity primary key,
  table_id       int not null references dining_table(table_id),
  txn_id         int references transaction(txn_id),     -- set when the bill is paid
  confirmed_by   int references staff(staff_id),
  status         text not null default 'Pending'
                 check (status in ('Pending','Confirmed','Served','Rejected','Cancelled')),
  payment_method text not null check (payment_method in ('Online','Cash')),
  reason         varchar(100),                           -- reject / cancel reason
  created_at     timestamptz not null default now()
);
create index on orders (table_id, status);

create table order_item (                               -- associative entity ORDERS >-< MENU_ITEM
  order_id   int not null references orders(order_id),
  item_id    int not null references menu_item(item_id),
  quantity   int not null check (quantity between 1 and 20),
  unit_price numeric(8,2) not null check (unit_price >= 0),   -- price copied at order time; 0.00 for a reward
  note       varchar(100),
  is_reward  boolean not null default false,
  primary key (order_id, item_id)
  -- A redeemed reward dish is placed in its OWN order for the table
  -- (status Confirmed, is_reward = true), so it never collides with the
  -- same dish bought in another order.
);

create table split_claim (                              -- participant claims one portion of an order item
  participant_id int not null references split_participant(participant_id),
  order_id       int not null,
  item_id        int not null,
  portion_no     int not null check (portion_no >= 1),
  primary key (participant_id, order_id, item_id, portion_no),
  foreign key (order_id, item_id) references order_item(order_id, item_id)
);

-- ---------------------------------------------------------------------
-- Module 4 – Queue and waiter calls (Clement Ho Jun Hao)
-- ---------------------------------------------------------------------
create table queue_ticket (
  ticket_id      int generated always as identity primary key,
  table_id       int references dining_table(table_id),  -- set when seated
  ticket_no      varchar(5) not null,                    -- e.g. A012, restarts each day
  name           varchar(40) not null,
  party_size     int not null check (party_size between 1 and 20),
  status         text not null default 'Waiting'
                 check (status in ('Waiting','Called','Seated','NoShow','Removed','Left')),
  removal_reason varchar(60),
  last_seen_at   timestamptz not null default now(),     -- updated by the ticket page poll
  called_at      timestamptz,
  created_at     timestamptz not null default now(),
  token          char(32) not null unique default new_token()   -- ADDED (NFR-10)
);
create index on queue_ticket (status, created_at);

create table service_request (
  request_id int generated always as identity primary key,
  table_id   int not null references dining_table(table_id),
  done_by    int references staff(staff_id),
  status     text not null default 'Open' check (status in ('Open','Done')),
  created_at timestamptz not null default now(),
  done_at    timestamptz
);
-- at most one open waiter call per table (FR-TB-05)
create unique index one_open_call_per_table on service_request (table_id) where status = 'Open';

-- ---------------------------------------------------------------------
-- Security: the React app never talks to the database directly.
-- Only the FastAPI backend connects (with the service-role key / DB URL),
-- so Row Level Security is switched on with no policies, which blocks
-- the public anon key completely.
-- ---------------------------------------------------------------------
do $$
declare t text;
begin
  foreach t in array array['staff','settings','menu_category','menu_item','ingredient','recipe',
    'stock_movement','dining_table','member','voucher','transaction','bill_split',
    'split_participant','points_movement','orders','order_item','split_claim',
    'queue_ticket','service_request']
  loop execute format('alter table %I enable row level security', t); end loop;
end $$;

-- Supabase Storage: create a PUBLIC bucket named  dish-photos
-- (Dashboard > Storage > New bucket). Uploads go through the backend only.
