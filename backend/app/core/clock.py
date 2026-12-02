"""One place that tells the time, in Malaysia time (UTC+8).

Business rules (8 s undo, 15 min restore, "today" for vouchers and queue
numbers) all ask this module, so the tests can freeze the clock.
"""
from datetime import date, datetime
from zoneinfo import ZoneInfo

MY_TZ = ZoneInfo("Asia/Kuala_Lumpur")


def now() -> datetime:
    return datetime.now(MY_TZ)


def today() -> date:
    return now().date()
