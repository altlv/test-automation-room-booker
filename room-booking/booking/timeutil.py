"""Parsing and formatting of dates and wall-clock times."""
from datetime import date as Date, datetime, timedelta, timezone

from .errors import validation


def to_text(minutes):
    return f'{minutes // 60:02d}:{minutes % 60:02d}'


def parse_time(value, field):
    if not isinstance(value, str) or len(value) != 5 or value[2] != ':' or not value.isascii() or not (value[:2] + value[3:]).isdigit():
        raise validation(f'{field} must be a time in HH:MM format', field)
    hours, minutes = int(value[:2]), int(value[3:])
    if hours > 24 or minutes > 59 or (hours == 24 and minutes):
        raise validation(f'{field} is not a valid time of day', field)
    return hours * 60 + minutes


YEARS = range(2000, 2101)       # far outside any booking; keeps date arithmetic away from the calendar's ends (E-22)


def parse_date(value, field='date'):
    if not isinstance(value, str) or len(value) != 10:
        raise validation(f'{field} must be a valid date in YYYY-MM-DD format', field)
    try:
        day = Date.fromisoformat(value)
    except ValueError:
        raise validation(f'{field} must be a valid date in YYYY-MM-DD format', field) from None
    if day.year not in YEARS:
        raise validation(f'{field} must be between {YEARS[0]} and {YEARS[-1]}', field)
    return day


def parse_moment(value, field):
    """A date and time without a zone, YYYY-MM-DDTHH:MM: office time of the building it is about."""
    if not isinstance(value, str) or len(value) != 16 or value[10] != 'T':
        raise validation(f'{field} must be a date and time in YYYY-MM-DDTHH:MM format', field)
    return f'{parse_date(value[:10], field)}T{to_text(parse_time(value[11:], field))}'


def local_dt(day, minutes):
    if isinstance(day, str):
        day = Date.fromisoformat(day)
    return datetime.combine(day, datetime.min.time()) + timedelta(minutes=minutes)


def iso_utc(moment):
    return moment.astimezone(timezone.utc).isoformat(timespec='seconds') if moment else None


def ceil_slot(minutes, slot=15):
    return -(-minutes // slot) * slot
