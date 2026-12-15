"""Shared weekday-only scheduling policy; historic rows remain untouched."""
from datetime import date, datetime, timedelta, timezone

from app.core.errors import BadRequest, Conflict
from app.timeutil import KST


def touches_weekend(start: datetime, end: datetime) -> bool:
    """Check the whole half-open interval in KST, not the UTC start weekday.

    UTC is the storage convention for legacy naive database timestamps.
    An event ending exactly at Saturday 00:00 does not occupy Saturday.
    """
    start = (start.replace(tzinfo=timezone.utc) if start.tzinfo is None else start).astimezone(KST)
    end = (end.replace(tzinfo=timezone.utc) if end.tzinfo is None else end).astimezone(KST)
    if end <= start:
        return start.weekday() >= 5
    day, last = start.date(), (end - timedelta(microseconds=1)).date()
    while day <= last:
        if day.weekday() >= 5:
            return True
        day += timedelta(days=1)
    return False


def ensure_weekday(start: datetime, end: datetime) -> None:
    try:
        if touches_weekend(start, end):
            raise Conflict("주말에는 상담 예약 및 강의를 등록할 수 없습니다", code="weekend_unavailable")
    except OverflowError:
        raise BadRequest("날짜 범위를 확인하세요.") from None


def exclude_dates(days: list[date], excluded: list[date] | None) -> list[date]:
    """Omit occurrences from this one request only. Never mark a calendar day unavailable."""
    if not excluded:
        return days
    skip = set(excluded)
    if not skip.issubset(days):
        raise BadRequest("반복 일정에 포함된 날짜만 제외할 수 있습니다.", code="invalid_exclusion")
    kept = [day for day in days if day not in skip]
    if not kept:
        raise BadRequest("등록할 날짜를 하루 이상 남겨 주세요.", code="no_dates")
    return kept
