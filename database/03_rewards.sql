-- =====================================================================
-- QuickServe – membership and points rules set by the owner
-- (run AFTER 03_additions.sql – sorted after it; safe to run more than once).
-- =====================================================================

-- Settings · Membership: RM spent for 1 point (whole points, rounded down) and the
-- fee to join (0 = free). Points come only from dishes marked "Earns points".
alter table settings add column if not exists rm_per_point int not null default 1;
alter table settings add column if not exists membership_fee numeric(6,2) not null default 0;
do $$ begin
  alter table settings add constraint rm_per_point_range check (rm_per_point between 1 and 1000);
exception when duplicate_object then null; end $$;
do $$ begin
  alter table settings add constraint membership_fee_range check (membership_fee between 0 and 1000);
exception when duplicate_object then null; end $$;

-- Dish form: "Earns points" (off = buying this dish gives no points)
alter table menu_item add column if not exists earns_points boolean not null default true;

-- A customer who joins while paying is charged the membership fee on that bill
alter table transaction add column if not exists membership_fee numeric(8,2) not null default 0;
