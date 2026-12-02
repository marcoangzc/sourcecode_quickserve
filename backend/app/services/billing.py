"""The bill maths – implemented ONCE and unit-tested (API.md section 8, NFR-13).

subtotal → voucher discount → service charge on the discounted subtotal →
SST on (discounted subtotal + service charge); every step rounded to RM0.01
with ROUND_HALF_UP. Points earned = floor(spend on dishes that earn points / RM per point),
set by the owner (Settings · Membership).
"""
from dataclasses import dataclass
from decimal import ROUND_FLOOR, ROUND_HALF_UP, Decimal

from app.core.money import r2

ZERO = Decimal("0.00")


@dataclass(frozen=True)
class Bill:
    subtotal: Decimal
    discount: Decimal
    discounted: Decimal
    service_charge: Decimal
    sst: Decimal
    total: Decimal

def discount_for(subtotal: Decimal, discount_type: str | None, value: Decimal | None) -> Decimal:
    """Amount voucher: min(value, subtotal). Percent voucher: round(subtotal × value / 100, 2)."""
    if not discount_type or value is None:
        return ZERO
    subtotal = r2(subtotal)
    if discount_type == "Amount":
        return r2(min(Decimal(value), subtotal))
    if discount_type == "Percent":
        return r2(subtotal * Decimal(value) / 100)
    raise ValueError(f"unknown discount type {discount_type}")


def calculate(subtotal, sc_rate, sst_rate, discount=ZERO) -> Bill:
    subtotal = r2(subtotal)
    discount = r2(min(Decimal(discount), subtotal))
    discounted = subtotal - discount
    service_charge = r2(discounted * Decimal(sc_rate) / 100)
    sst = r2((discounted + service_charge) * Decimal(sst_rate) / 100)
    total = discounted + service_charge + sst
    return Bill(subtotal, discount, discounted, service_charge, sst, r2(total))


def points_for(spend, rm_per_point: int = 1) -> int:
    """1 point for every `rm_per_point` ringgit spent, whole points only (rounded down).
    `spend` is the price of the dishes that earn points. Points are never money."""
    per = max(int(rm_per_point or 1), 1)
    return int((Decimal(spend) / per).to_integral_value(rounding=ROUND_FLOOR))


ROUND_TO = Decimal("0.05")     # Malaysia: every bill total is rounded to the nearest 5 sen


def rounding_for(total) -> Decimal:
    """The bill total is rounded to the nearest 5 sen for EVERY payment method (cash, card,
    e-wallet, online banking), shown on the receipt as "Rounding adj."
    (x.x1, x.x2 → down to x.x0; x.x3, x.x4 → up to x.x5; x.x6, x.x7 → down to x.x5; x.x8, x.x9 → up).
    Returns the adjustment (−0.02 … +0.02)."""
    total = r2(total)
    return (total / ROUND_TO).quantize(Decimal(1), rounding=ROUND_HALF_UP) * ROUND_TO - total


def change_due(total, tendered) -> Decimal:
    return r2(Decimal(tendered) - Decimal(total))
