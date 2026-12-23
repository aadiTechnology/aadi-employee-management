"""The arithmetic of leave allowances, kept free of the database so it can be read and tested on its own."""
from __future__ import annotations

import calendar
from datetime import date


def first_month(year: int, joining: date | None) -> int:
    """The first month of this year a person earns leave: January, or the month they joined. 13 when they join after the year."""
    if joining is None or joining.year < year:
        return 1
    return joining.month if joining.year == year else 13


def earned(yearly_days: float, year: int, month: int, joining: date | None) -> float:
    """Days earned by the end of ``month``: a twelfth of the yearly days for every month from the first one, the month of joining included."""
    return round(yearly_days * max(month - first_month(year, joining) + 1, 0) / 12, 2)


def months_after(d: date, months: int) -> date:
    y, m = divmod(d.month - 1 + months, 12)
    return date(d.year + y, m + 1, min(d.day, calendar.monthrange(d.year + y, m + 1)[1]))


def month_short_of(yearly_days: float, year: int, joining: date | None, taken: list[tuple[int, float]], month: int, days: float) -> tuple[int, float] | None:
    """``taken`` is (month the leave ends, days) for leave already counted this year. Returns None when a new ``days`` ending in ``month`` fits, else
    (the first month where more would be used than earned, the days still free in that month). Later months are checked too: an earlier request
    must not use up days a later, already approved one relies on."""
    for m in sorted({month, *(t for t, _ in taken if t > month)}):
        free = earned(yearly_days, year, m, joining) - sum(d for t, d in taken if t <= m)
        if days > free + 1e-9:
            return m, max(free, 0)
    return None
