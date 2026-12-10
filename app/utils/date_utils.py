import re
from datetime import date

MONTH_NAMES = {
    "january": 1, "february": 2, "march": 3, "april": 4,
    "may": 5, "june": 6, "july": 7, "august": 8,
    "september": 9, "october": 10, "november": 11, "december": 12,
    "jan": 1, "feb": 2, "mar": 3, "apr": 4,
    "jun": 6, "jul": 7, "aug": 8, "sep": 9,
    "oct": 10, "nov": 11, "dec": 12,
}

QUARTER_MONTHS = {
    1: ("01", "03"),
    2: ("04", "06"),
    3: ("07", "09"),
    4: ("10", "12"),
}


def parse_period(text: str) -> str | None:
    """Return 'YYYY-MM' if the text contains a recognisable month+year."""
    text_lower = text.lower().strip()

    m = re.search(r"(\d{4})[-/](\d{1,2})", text_lower)
    if m:
        return f"{m.group(1)}-{int(m.group(2)):02d}"

    for name, num in MONTH_NAMES.items():
        if name in text_lower:
            ym = re.search(r"\b(20\d{2})\b", text_lower)
            if ym:
                return f"{ym.group(1)}-{num:02d}"
            return None
    return None


def extract_month_name(text: str) -> int | None:
    text_lower = text.lower()
    for name, num in MONTH_NAMES.items():
        if name in text_lower:
            return num
    return None


def extract_year(text: str) -> int | None:
    m = re.search(r"\b(20\d{2})\b", text)
    if m:
        return int(m.group(1))
    return None


def extract_quarter(text: str) -> int | None:
    m = re.search(r"\bq([1-4])\b", text.lower())
    if m:
        return int(m.group(1))
    return None


def period_start_end(period: str) -> tuple[date, date]:
    """Given 'YYYY-MM', return (first_day, last_day)."""
    year, month = int(period[:4]), int(period[5:7])
    first = date(year, month, 1)
    if month == 12:
        last = date(year, 12, 31)
    else:
        last = date(year, month + 1, 1).replace(day=1)
        from datetime import timedelta
        last = last - timedelta(days=1)
    return first, last


def quarter_start_end(year: int, quarter: int) -> tuple[date, date]:
    sm, em = QUARTER_MONTHS[quarter]
    start = date(year, int(sm), 1)
    end_month = int(em)
    if end_month == 12:
        end = date(year, 12, 31)
    else:
        from datetime import timedelta
        end = date(year, end_month + 1, 1) - timedelta(days=1)
    return start, end


def ytd_start_end(year: int, up_to_month: int | None = None) -> tuple[date, date]:
    start = date(year, 1, 1)
    if up_to_month:
        from datetime import timedelta
        if up_to_month == 12:
            end = date(year, 12, 31)
        else:
            end = date(year, up_to_month + 1, 1) - timedelta(days=1)
    else:
        end = date(year, 12, 31)
    return start, end
