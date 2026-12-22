"""Holiday and season decorations: a strip along the top of each page that follows the New Zealand calendar.

Holidays win over the season. Each person can turn them off under Settings, Appearance (they're on to start with).
The drawings are in app/static/deco/<key>.svg.
"""
from datetime import date, timedelta

# Te Kāhui o Matariki Public Holiday Act 2022: the Friday holiday for each year
MATARIKI = {
    2022: (6, 24), 2023: (7, 14), 2024: (6, 28), 2025: (6, 20), 2026: (7, 10), 2027: (6, 25), 2028: (7, 14),
    2029: (7, 6), 2030: (6, 21), 2031: (7, 11), 2032: (7, 2), 2033: (6, 24), 2034: (7, 7), 2035: (6, 29),
    2036: (7, 18), 2037: (7, 10), 2038: (6, 25), 2039: (7, 15), 2040: (7, 6), 2041: (7, 19), 2042: (7, 11),
    2043: (7, 3), 2044: (6, 24), 2045: (7, 7), 2046: (6, 29), 2047: (7, 19), 2048: (7, 3), 2049: (6, 25),
    2050: (7, 15), 2051: (6, 30), 2052: (6, 21),
}

SEASONS = {  # New Zealand seasons by month
    12: "summer", 1: "summer", 2: "summer", 3: "autumn", 4: "autumn", 5: "autumn",
    6: "winter", 7: "winter", 8: "winter", 9: "spring", 10: "spring", 11: "spring",
}
LABELS = {
    "christmas": "Meri Kirihimete", "newyear": "Happy New Year", "waitangi": "Waitangi Day",
    "easter": "Happy Easter", "anzac": "Anzac Day", "matariki": "Mānawatia a Matariki",
    "guyfawkes": "Guy Fawkes", "summer": "Summer", "autumn": "Autumn", "winter": "Winter", "spring": "Spring",
}


def easter(year: int) -> date:
    """Easter Sunday (the Gregorian computus)."""
    a, b, c = year % 19, year // 100, year % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    m = (32 + 2 * e + 2 * i - h - k) % 7
    n = (a + 11 * h + 22 * m) // 451
    month, day = divmod(h + m - 7 * n + 114, 31)
    return date(year, month, day + 1)


def holiday(d: date) -> str | None:
    """The holiday decoration for a day, if any."""
    if d.month == 12 and d.day <= 26:
        return "christmas"
    if (d.month == 12 and d.day == 31) or (d.month == 1 and d.day <= 2):
        return "newyear"
    if d.month == 2 and d.day == 6:
        return "waitangi"
    sunday = easter(d.year)
    if sunday - timedelta(days=2) <= d <= sunday + timedelta(days=1):
        return "easter"
    if d.month == 4 and d.day == 25:
        return "anzac"
    if d.year in MATARIKI:
        friday = date(d.year, *MATARIKI[d.year])
        if friday - timedelta(days=4) <= d <= friday + timedelta(days=2):  # the week of the holiday, to Sunday
            return "matariki"
    if d.month == 11 and d.day == 5:
        return "guyfawkes"
    return None


def for_day(d: date) -> dict:
    """{"key", "label", "holiday"} for the strip shown on day d."""
    key = holiday(d)
    return {"key": key or SEASONS[d.month], "label": LABELS[key or SEASONS[d.month]], "holiday": bool(key)}
