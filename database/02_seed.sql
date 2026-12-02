-- =====================================================================
-- QuickServe – demo data (matches the names used in the UI mockups)
-- Development only. Every demo account's password is:  Demo@1234
-- Passwords are bcrypt hashes made with pgcrypto ($2a$ format, which
-- Python's bcrypt / passlib can verify).
-- =====================================================================

insert into settings (setting_id, service_charge_rate, sst_rate, party_limit, hold_minutes,
                      closed_flag_minutes, cashier_photos, photo_approval)
values (1, 10.00, 6.00, null, 5, 20, true, false);
-- (A fresh install defaults to 0 % / 0 %; 10 % / 6 % is used here so the
--  bill examples in the report can be reproduced: RM35.40 -> RM41.28.)

insert into staff (name, login_id, password_hash, role, status) values
  ('Mei Ling',       'meiling', crypt('Demo@1234', gen_salt('bf', 10)), 'Owner',   'Active'),
  ('Aina',           'aina',    crypt('Demo@1234', gen_salt('bf', 10)), 'Cashier', 'Active'),
  ('Kumar',          'kumar',   crypt('Demo@1234', gen_salt('bf', 10)), 'Cashier', 'Active'),
  ('Kitchen tablet', 'kitchen', crypt('Demo@1234', gen_salt('bf', 10)), 'Kitchen', 'Active'),
  ('Farah',          'farah',   crypt('Demo@1234', gen_salt('bf', 10)), 'Cashier', 'Inactive');

insert into menu_category (name) values ('Rice'), ('Noodles'), ('Bread'), ('Drinks');

insert into menu_item (category_id, name, price, description, photo_status, reward_points, is_available) values
  ((select category_id from menu_category where name='Rice'),    'Nasi Lemak Ayam',     9.50, 'Coconut rice, fried chicken, sambal, egg and peanuts', 'Live', 1290, true),
  ((select category_id from menu_category where name='Rice'),    'Nasi Goreng Kampung', 8.50, 'Village-style fried rice with anchovies',              'Live', null, true),
  ((select category_id from menu_category where name='Noodles'), 'Mee Goreng Mamak',    8.90, 'Spicy fried yellow noodles',                           'Live', null, true),
  ((select category_id from menu_category where name='Bread'),   'Roti Canai (2 pcs)',  3.00, 'Flatbread with dhal',                                  'None', 300,  true),
  ((select category_id from menu_category where name='Drinks'),  'Teh Tarik',           2.50, 'Pulled milk tea',                                      'Live', 200,  true),
  ((select category_id from menu_category where name='Drinks'),  'Milo Ais',            3.50, 'Iced chocolate malt',                                  'Live', 250,  true);

insert into ingredient (name, unit, current_stock, min_level) values
  ('Rice',           'g',     8000, 2000),
  ('Chicken',        'g',     4000, 1500),
  ('Egg',            'piece',   30,   12),
  ('Sambal',         'g',     1500,  500),
  ('Yellow noodles', 'g',     3000, 1000),
  ('Flour',          'g',     5000, 1500),
  ('Tea leaves',     'g',      600,  200),
  ('Condensed milk', 'ml',    3000, 1000),
  ('Milo powder',    'g',      150,  300),     -- below minimum: shows the low-stock alert
  ('Anchovies',      'g',      800,  200);

-- recipe quantities are per serving
insert into recipe (item_id, ingredient_id, qty_used)
select m.item_id, i.ingredient_id, q.qty
from (values
  ('Nasi Lemak Ayam','Rice',150), ('Nasi Lemak Ayam','Chicken',120), ('Nasi Lemak Ayam','Egg',1), ('Nasi Lemak Ayam','Sambal',40),
  ('Nasi Goreng Kampung','Rice',180), ('Nasi Goreng Kampung','Egg',1), ('Nasi Goreng Kampung','Anchovies',20),
  ('Mee Goreng Mamak','Yellow noodles',180), ('Mee Goreng Mamak','Egg',1), ('Mee Goreng Mamak','Sambal',20),
  ('Roti Canai (2 pcs)','Flour',160),
  ('Teh Tarik','Tea leaves',5), ('Teh Tarik','Condensed milk',30),
  ('Milo Ais','Milo powder',25), ('Milo Ais','Condensed milk',20)
) as q(dish, ing, qty)
join menu_item m on m.name = q.dish
join ingredient i on i.name = q.ing;

-- opening stock recorded as stock-in by the owner
insert into stock_movement (ingredient_id, staff_id, type, quantity, reason)
select ingredient_id, (select staff_id from staff where login_id='meiling'), 'StockIn', current_stock, 'Opening stock'
from ingredient;

-- 15 tables; T13 has 8 seats, so the walk-in party limit is 8
insert into dining_table (label, capacity, area)
select 'T' || n,
       case when n = 13 then 8 when n in (11,12,14,15) then 6 when n in (1,2,3) then 2 else 4 end,
       case when n <= 10 then 'Indoor' else 'Outdoor' end
from generate_series(1, 15) as n;

insert into member (name, phone, email, points, joined_at) values
  ('Siti Aminah', '0123456789', 'siti.aminah@example.com', 1240, '2026-03-14'),
  ('Kavitha Raj', '0167788990', null,                        120, '2026-10-02');
insert into points_movement (member_id, type, points, reason)
select member_id, 'Adjust', points, 'Opening balance (demo data)' from member;

insert into voucher (code, discount_type, value, min_bill, start_date, end_date, members_only, status) values
  ('RAYA5',     'Amount',   5.00, 30.00, '2026-11-01', '2026-12-31', false, 'Active'),
  ('MERDEKA10', 'Percent', 10.00, 20.00, '2026-08-25', '2026-08-31', false, 'Active'),   -- expired
  ('MEMBER10',  'Percent', 10.00,  0.00, '2026-01-01', null,         true,  'Active');   -- No end date
