"""
Israel's holidays for «הוספת חגים לשנה» (CONCEPT.md §11) — computed from the Hebrew calendar in code, no outside call.
The arithmetic is the standard one (Reingold & Dershowitz, «Calendrical Calculations»): the molad of Tishrei and the
postponements give 1 Tishrei; the other dates are fixed distances from it. Only the days the office is normally closed;
the list in the settings stays editable (a person adds / removes eves, closing days…).
"""
from __future__ import annotations

from datetime import date, timedelta

HEBREW_EPOCH = -1373427        # R.D. (= date.toordinal) of 1 Tishrei, year 1


def _elapsed(year: int) -> int:
    months = (235 * year - 234) // 19
    parts = 12084 + 13753 * months
    day = 29 * months + parts // 25920
    return day + 1 if (3 * (day + 1)) % 7 < 3 else day


def _correction(year: int) -> int:
    ny0, ny1, ny2 = _elapsed(year - 1), _elapsed(year), _elapsed(year + 1)
    if ny2 - ny1 == 356:
        return 2
    if ny1 - ny0 == 382:
        return 1
    return 0


def rosh_hashana(hebrew_year: int) -> date:
    return date.fromordinal(HEBREW_EPOCH + _elapsed(hebrew_year) + _correction(hebrew_year))


def _independence(pesach: date) -> date:
    """5 Iyar, moved as the law says: Friday / Saturday → the Thursday before, Monday → Tuesday."""
    d = pesach + timedelta(days=20)
    wd = d.weekday()                       # Monday = 0
    if wd == 4:
        return d - timedelta(days=1)
    if wd == 5:
        return d - timedelta(days=2)
    if wd == 0:
        return d + timedelta(days=1)
    return d


def for_year(year: int) -> list[dict]:
    """The holidays that fall in the Gregorian `year`: spring ones of Hebrew year year+3760, autumn ones of year+3761."""
    spring_year = year + 3760
    pesach = rosh_hashana(spring_year + 1) - timedelta(days=163)          # 15 Nisan
    rh = rosh_hashana(spring_year + 1)                                     # 1 Tishrei of the autumn
    days = [
        (pesach, "פסח"),
        (pesach + timedelta(days=6), "שביעי של פסח"),
        (_independence(pesach), "יום העצמאות"),
        (pesach + timedelta(days=50), "שבועות"),
        (rh, "ראש השנה"),
        (rh + timedelta(days=1), "ראש השנה (יום ב׳)"),
        (rh + timedelta(days=9), "יום כיפור"),
        (rh + timedelta(days=14), "סוכות"),
        (rh + timedelta(days=21), "שמחת תורה"),
    ]
    return [{"date": d.isoformat(), "name": n} for d, n in days if d.year == year]
