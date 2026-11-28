"""October 2026 payroll period. Rules are fixed for this exercise."""

from datetime import date, timedelta
from decimal import Decimal

PERIOD_ID = "2026-10"
PERIOD_START = date(2026, 10, 1)
PERIOD_END = date(2026, 10, 31)

FX = {
    "USD": Decimal("1"),
    "EUR": Decimal("1.08"),
    "RSD": Decimal("0.0092"),
}

WITHHOLDING_RATE = Decimal("0.10")
WITHHOLDING_COUNTRY = "RS"
WITHHOLDING_CONTRACT = "FTE_MONTHLY"

PAYONEER_RATE = Decimal("0.02")
PAYONEER_CAP = Decimal("30")
WISE_FEE = Decimal("5")

FTE = "FTE_MONTHLY"
HOURLY = "HOURLY"
PER_LESSON = "PER_LESSON"

EXPECTED_ACTIVITY = {
    HOURLY: ("SolidTime", "hours"),
    PER_LESSON: ("Dash", "lessons"),
}


def weekday_count(start: date, end: date) -> int:
    """Inclusive Monday–Friday count. This calendar has no public holidays."""
    if start > end:
        return 0
    days = 0
    cursor = start
    while cursor <= end:
        if cursor.weekday() < 5:
            days += 1
        cursor += timedelta(days=1)
    return days


def month_working_days() -> int:
    return weekday_count(PERIOD_START, PERIOD_END)
