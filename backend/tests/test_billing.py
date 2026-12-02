"""Billing maths – the test cases from the report (API.md section 8). 10 % SC, 6 % SST."""
from decimal import Decimal as D

from app.services import billing


def test_case_1_no_voucher():
    b = billing.calculate(D("35.40"), 10, 6)
    assert (b.service_charge, b.sst, b.total) == (D("3.54"), D("2.34"), D("41.28"))


def test_case_2_raya5():
    disc = billing.discount_for(D("35.40"), "Amount", D("5.00"))
    b = billing.calculate(D("35.40"), 10, 6, disc)
    assert b.discounted == D("30.40")
    assert (b.service_charge, b.sst, b.total) == (D("3.04"), D("2.01"), D("35.45"))
    assert billing.points_for(b.total) == 35


def test_case_3_cash_and_change():
    b = billing.calculate(D("21.50"), 10, 6)
    assert (b.service_charge, b.sst, b.total) == (D("2.15"), D("1.42"), D("25.07"))
    assert billing.change_due(b.total, D("50")) == D("24.93")


def test_case_4_reward_line_is_zero():
    b = billing.calculate(D("0.00") + D("8.00"), 10, 6)
    assert (b.service_charge, b.sst, b.total) == (D("0.80"), D("0.53"), D("9.33"))
    assert billing.points_for(b.total) == 9


def test_amount_voucher_never_more_than_subtotal():
    assert billing.discount_for(D("3.00"), "Amount", D("5.00")) == D("3.00")
    assert billing.calculate(D("3.00"), 10, 6, D("3.00")).total == D("0.00")


def test_percent_voucher_rounds_half_up():
    assert billing.discount_for(D("35.45"), "Percent", D("10")) == D("3.55")  # 3.545 -> 3.55


def test_zero_rates():
    b = billing.calculate(D("12.34"), 0, 0)
    assert b.total == D("12.34") and b.service_charge == b.sst == D("0.00")


def test_points_round_down():
    assert billing.points_for(D("41.99")) == 41
    assert billing.points_for(D("0.99")) == 0


def test_points_rate_set_by_owner():
    # RM10 = 1 point, whole points only
    assert billing.points_for(D("41.99"), 10) == 4
    assert billing.points_for(D("9.99"), 10) == 0
    assert billing.points_for(D("100.00"), 10) == 10
