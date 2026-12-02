-- Issue #21: a removed dish (status 'Inactive') no longer reserves its name.
-- Dish names are unique among ACTIVE dishes only (case-insensitive). Old receipts keep their item_id,
-- so a new dish with a removed dish's name never mixes with its history.
-- Idempotent: safe to run more than once.
alter table menu_item drop constraint if exists menu_item_name_key;
create unique index if not exists menu_item_name_active on menu_item (lower(name)) where status = 'Active';
