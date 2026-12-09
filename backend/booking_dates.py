import re
from calendar import day_name, month_name
from datetime import date, timedelta

WEEKDAYS = {name.lower(): index for index, name in enumerate(day_name)}
MONTHS = {name.lower(): index for index, name in enumerate(month_name) if name}
RELATIVE_DAYS = {"yesterday": -1, "today": 0, "tomorrow": 1, "the day after tomorrow": 2, "day after tomorrow": 2}
DAY_OF_MONTH = r"(?P<day>\d{1,2})(?:st|nd|rd|th)?"
MONTH = r"(?P<month>[a-z]+)"
YEAR = r"(?:(?:\s*,\s*|\s+)(?P<year>\d{4}))?"
MONTH_AND_DAY = re.compile(rf"{MONTH}\s+{DAY_OF_MONTH}{YEAR}")
DAY_AND_MONTH = re.compile(rf"{DAY_OF_MONTH}(?:\s+of)?\s+{MONTH}{YEAR}")


def spoken_date(day: date) -> str:
    return f"{day_name[day.weekday()]}, {month_name[day.month]} {day.day}, {day.year}"


def resolve_booking_date(phrase: str, today: date) -> date | None:
    normalized = " ".join(phrase.casefold().strip(" ,.").split())
    if normalized in RELATIVE_DAYS:
        return today + timedelta(days=RELATIVE_DAYS[normalized])
    weekday = WEEKDAYS.get(normalized.removeprefix("next ").removeprefix("this "))
    if weekday is not None:
        if normalized.startswith("next "):
            return today + timedelta(days=7 - today.weekday() + weekday)
        return today + timedelta(days=(weekday - today.weekday()) % 7)
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", normalized):
        try:
            return date.fromisoformat(normalized)
        except ValueError:
            return None

    # A spoken date can include its weekday. Validate it when present.
    weekday_prefix, separator, remainder = normalized.replace(",", " ", 1).partition(" ")
    expected_weekday = WEEKDAYS.get(weekday_prefix)
    if expected_weekday is not None and separator:
        normalized = remainder.strip()
    match = MONTH_AND_DAY.fullmatch(normalized) or DAY_AND_MONTH.fullmatch(normalized)
    if match is None or match["month"] not in MONTHS:
        return None
    month = MONTHS[match["month"]]
    day = int(match["day"])
    year = int(match["year"]) if match["year"] else today.year
    # Roll an omitted year only around the new-year booking boundary.
    if not match["year"] and today.month == 12 and month == 1:
        year += 1
    try:
        resolved = date(year, month, day)
    except ValueError:
        return None
    if expected_weekday is not None and resolved.weekday() != expected_weekday:
        return None
    return resolved
