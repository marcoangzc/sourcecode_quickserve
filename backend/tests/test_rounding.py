"""Every bill total is rounded to the nearest 5 sen – cash, card, e-wallet and online banking alike."""
from decimal import Decimal

import pytest

from app.services.billing import rounding_for
from tests.conftest import sql
from tests.test_orders import place, token
from tests.test_payments import CASE_35_40, tid


@pytest.mark.parametrize("total,adj", [("41.20", "0.00"), ("41.21", "-0.01"), ("41.22", "-0.02"), ("41.23", "0.02"),
                                       ("41.24", "0.01"), ("41.25", "0.00"), ("41.26", "-0.01"), ("41.27", "-0.02"),
                                       ("41.28", "0.02"), ("41.29", "0.01"), ("0.01", "-0.01")])
def test_rounding_rule(total, adj):
    assert rounding_for(Decimal(total)) == Decimal(adj)


def ready(client, db, cashier):
    o = place(client, db, CASE_35_40)
    client.post(f"/api/orders/{o['order_id']}/confirm", headers=cashier)


def test_bills_show_rounded_total(client, db, cashier):
    ready(client, db, cashier)
    b = client.get(f"/api/bill/{tid(db, 'T3')}", headers=cashier).json()
    assert (b["bill_total"], b["rounding"], b["total"]) == ("41.28", "0.02", "41.30")
    assert client.get("/api/public/bill", params={"table_token": token(db)}).json()["total"] == "41.30"
    assert client.get("/api/public/table-orders", params={"table_token": token(db)}).json()["bill"]["total"] == "41.30"
    i = client.post("/api/public/payments/cash-intent", json={"table_token": token(db)}).json()
    assert (i["total"], i["rounding"]) == ("41.30", "0.02")


def test_cash_payment_is_rounded(client, db, cashier):
    ready(client, db, cashier)
    tbl = tid(db, "T3")
    bad = client.post("/api/payments/cash", headers=cashier, json={"table_id": tbl, "cash_tendered": "41.28"})
    assert bad.status_code == 400 and "41.30" in bad.text
    r = client.post("/api/payments/cash", headers=cashier, json={"table_id": tbl, "cash_tendered": "50"})
    assert r.json()["total"] == "41.30" and r.json()["change"] == "8.70"
    rc = client.get(f"/api/public/receipts/{r.json()['receipt_token']}").json()
    assert (rc["bill_total"], rc["rounding"], rc["total"], rc["change"]) == ("41.28", "0.02", "41.30", "8.70")


def test_card_at_counter_is_rounded_too(client, db, cashier):
    ready(client, db, cashier)
    r = client.post("/api/payments/cash", headers=cashier, json={"table_id": tid(db, "T3"), "method": "Card"})
    assert r.status_code == 200 and r.json()["total"] == "41.30"
    assert sql(db, "select rounding from transaction order by txn_id desc limit 1").scalar() == Decimal("0.02")


def test_online_charges_the_rounded_total(client, db, cashier):
    ready(client, db, cashier)
    r = client.post("/api/public/payments/online", json={"table_token": token(db), "method": "EWallet"})
    assert r.status_code == 200, r.text
    sess = r.json()["checkout_url"].rsplit("/", 1)[-1]
    assert client.get(f"/api/sandbox/checkout/{sess}").json()["amount"] == "41.30"
