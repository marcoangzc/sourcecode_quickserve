"""Money helpers: always Decimal, always 2 decimals, ROUND_HALF_UP (NFR-13)."""
from decimal import ROUND_HALF_UP, Decimal
from typing import Annotated

from pydantic import BeforeValidator, PlainSerializer

CENT = Decimal("0.01")


def r2(value) -> Decimal:
    return Decimal(value).quantize(CENT, rounding=ROUND_HALF_UP)


def _parse(value):
    if isinstance(value, float):
        value = repr(value)
    if isinstance(value, str):
        value = value.strip().removeprefix("RM").strip()
    try:
        d = Decimal(value)
    except Exception:
        raise ValueError("Enter an amount such as 12.50.")
    if not d.is_finite():
        raise ValueError("Enter an amount such as 12.50.")
    if d != d.quantize(CENT):
        raise ValueError("Use at most 2 decimal places, for example 12.50.")
    return d


def fmt(d: Decimal | None) -> str | None:
    return None if d is None else f"{r2(d):.2f}"


# Money in request/response bodies: parsed from "12.50" or 12.5, sent back as "12.50".
Money = Annotated[Decimal, BeforeValidator(_parse), PlainSerializer(fmt, return_type=str)]


def qty(d) -> str | None:
    """Stock quantity without trailing zeros or exponent: 150, 12.5"""
    if d is None:
        return None
    d = Decimal(d)
    return format(d.quantize(Decimal(1)) if d == d.to_integral_value() else d.normalize(), "f")
