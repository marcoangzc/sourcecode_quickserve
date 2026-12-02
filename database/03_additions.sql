-- =====================================================================
-- QuickServe – columns added while coding (run AFTER 01_schema.sql and
-- 02_seed.sql; safe to run more than once).
-- Each one is needed by a rule in SYSTEM_CONTEXT.md / API.md or by a state
-- on the approved UI board (design/) that the 19-table schema had no place
-- for. See docs/DECISIONS.md. Update the ERD / class diagram in the report
-- if you keep them.
-- =====================================================================

-- ---------------------------------------------------------------- menu
-- FR-MN-03: reason shown to the cashier when the owner rejects a pending dish photo
alter table menu_item add column if not exists photo_note varchar(100);
-- FR-MN-03: a cashier's photo waits here for approval; customers keep the live photo_url
alter table menu_item add column if not exists pending_photo_url varchar(255);
alter table menu_item add column if not exists pending_photo_by  int references staff(staff_id);
alter table menu_item add column if not exists pending_photo_at  timestamptz;
-- Board: "Spicy (shows a fire icon)" on Add dish and the customer menu
alter table menu_item add column if not exists is_spicy boolean not null default false;

-- ---------------------------------------------------------------- settings
-- Board, Staff · Permissions: "Mark dishes unavailable" switch for cashiers
alter table settings add column if not exists cashier_unavailable boolean not null default true;
-- Board, Settings · Walk-in queue: "Ask 'Still here?' at 2 groups ahead"
alter table settings add column if not exists ask_still_here boolean not null default true;

-- ---------------------------------------------------------------- tables
-- Board, Tables & QR: QR token column ("Replaced 7:58 pm")
alter table dining_table add column if not exists qr_replaced_at timestamptz not null default now();

-- ---------------------------------------------------------------- orders
-- FR-OR-03: when the order was marked served, for the 8-second Undo
alter table orders add column if not exists served_at timestamptz;
-- FR-OR-03: "what staff changed" shown to the customer after an edit
alter table orders add column if not exists edit_note varchar(200);
-- Board, Table detail: "Order #1044 · confirmed 7:26 pm"
alter table orders add column if not exists confirmed_at timestamptz;

-- ---------------------------------------------------------------- demo data only
-- The two spicy dishes drawn on the board (harmless if the dishes do not exist).
update menu_item set is_spicy = true where name in ('Nasi Lemak Ayam', 'Mee Goreng Mamak') and not is_spicy;

-- ---------------------------------------------------------------- payments and members (step 6)
-- Board, Void approval · Voided record: "Requested by Aina (Cashier) · Approved by Mei Ling (Owner)", time
alter table transaction add column if not exists void_requested_by int references staff(staff_id);
alter table transaction add column if not exists voided_at timestamptz;
-- Board, Members and points · Deactivated member: "Deactivated 18 Nov 2026 by Mei Ling"
alter table member add column if not exists deactivated_at timestamptz;
alter table member add column if not exists deactivated_by int references staff(staff_id);

-- ---------------------------------------------------------------- walk-in queue (step 7)
-- Board, Queue list: 'Said "I'm here" 1 min ago' (also stops asking "Are you still nearby?")
alter table queue_ticket add column if not exists here_at timestamptz;
-- Board: "Removed 7:51 pm · Restore by 8:06 pm", "Called 7:37 pm, released 7:42 pm" (seated/no-show/removed/left time)
alter table queue_ticket add column if not exists closed_at timestamptz;

-- ---------------------------------------------------------------- refunds (step 9)
-- Board, Transactions · Refunded record: "Refunded RM9.50 · Mei Ling, 8:20 pm"
alter table transaction add column if not exists refunded_by int references staff(staff_id);
alter table transaction add column if not exists refunded_at timestamptz;
