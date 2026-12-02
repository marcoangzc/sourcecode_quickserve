-- Online banking (FPX) as its own payment method (API.md §10). With Billplz the customer chooses
-- card, FPX online banking or an e-wallet on Billplz's page; the backend records what Billplz reports.
-- Idempotent: safe to run more than once.
alter table transaction drop constraint if exists transaction_method_check;
alter table transaction add constraint transaction_method_check
  check (method in ('Card', 'EWallet', 'OnlineBanking', 'Cash'));
