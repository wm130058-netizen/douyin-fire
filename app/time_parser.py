from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta


@dataclass(frozen=True)
class ParsedTimeResult:
    dt: datetime | None
    is_today: bool
    uncertain: bool = False
    reason: str = ""


_RE_MINUTES_AGO = re.compile(r"^(\d+)\s*分钟前$")
_RE_HOURS_AGO = re.compile(r"^(\d+)\s*小时前$")
_RE_TODAY_HHMM = re.compile(r"^今天\s*(\d{1,2}):(\d{2})$")
_RE_YESTERDAY = re.compile(r"^昨天(?:\s*(\d{1,2}):(\d{2}))?$")
_RE_DAY_BEFORE = re.compile(r"^前天(?:\s*(\d{1,2}):(\d{2}))?$")
_RE_BARE_HHMM = re.compile(r"^(\d{1,2}):(\d{2})$")
_RE_WEEKDAY = re.compile(r"^(?:星期|周)[一二三四五六日天](?:\s*(\d{1,2}):(\d{2}))?$")
_RE_CN_MONTH_DAY = re.compile(r"^(?:(\d{4})年)?(\d{1,2})月(\d{1,2})日(?:\s*(\d{1,2}):(\d{2}))?$")
_RE_ISO_DATE = re.compile(r"^(\d{4})[-/](\d{1,2})[-/](\d{1,2})(?:\s+(\d{1,2}):(\d{2}))?$")
_RE_SHORT_DATE = re.compile(r"^(\d{1,2})[-/](\d{1,2})(?:\s+(\d{1,2}):(\d{2}))?$")


def parse_douyin_time(raw: str, now: datetime | None = None) -> ParsedTimeResult:
    """Parse Douyin chat timestamp strings into a local datetime and today-status."""
    now = now or datetime.now()
    text = re.sub(r"\s+", " ", (raw or "").strip())
    if not text:
        return ParsedTimeResult(dt=None, is_today=False, reason="empty")

    if text == "刚刚":
        near_midnight = now.hour == 0 and now.minute < 3
        return ParsedTimeResult(
            dt=now,
            is_today=not near_midnight,
            uncertain=near_midnight,
            reason="just_now_near_midnight" if near_midnight else "just_now",
        )

    m = _RE_MINUTES_AGO.match(text)
    if m:
        mins = int(m.group(1))
        dt = now - timedelta(minutes=mins)
        midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
        if now.hour == 0 and abs((dt - midnight).total_seconds()) <= 180:
            return ParsedTimeResult(dt=dt, is_today=False, uncertain=True, reason="minutes_ago_near_midnight")
        return ParsedTimeResult(dt=dt, is_today=dt.date() == now.date(), reason="minutes_ago")

    m = _RE_HOURS_AGO.match(text)
    if m:
        hours = int(m.group(1))
        dt = now - timedelta(hours=hours)
        if now.hour == 0 and dt.date() == now.date():
            return ParsedTimeResult(dt=dt, is_today=False, uncertain=True, reason="hours_ago_near_midnight")
        return ParsedTimeResult(dt=dt, is_today=dt.date() == now.date(), reason="hours_ago")

    m = _RE_TODAY_HHMM.match(text)
    if m:
        hour, minute = int(m.group(1)), int(m.group(2))
        dt = _safe_replace_time(now, hour, minute)
        if dt is None:
            return ParsedTimeResult(dt=None, is_today=False, reason="invalid_today_hhmm")
        return ParsedTimeResult(dt=dt, is_today=True, reason="today_hhmm")

    m = _RE_YESTERDAY.match(text)
    if m:
        base = now - timedelta(days=1)
        hour = int(m.group(1)) if m.group(1) else 12
        minute = int(m.group(2)) if m.group(2) else 0
        dt = _safe_replace_time(base, hour, minute)
        return ParsedTimeResult(dt=dt, is_today=False, reason="yesterday")

    m = _RE_DAY_BEFORE.match(text)
    if m:
        base = now - timedelta(days=2)
        hour = int(m.group(1)) if m.group(1) else 12
        minute = int(m.group(2)) if m.group(2) else 0
        dt = _safe_replace_time(base, hour, minute)
        return ParsedTimeResult(dt=dt, is_today=False, reason="day_before_yesterday")

    m = _RE_BARE_HHMM.match(text)
    if m:
        hour, minute = int(m.group(1)), int(m.group(2))
        dt = _safe_replace_time(now, hour, minute)
        if dt is None:
            return ParsedTimeResult(dt=None, is_today=False, reason="invalid_hhmm")

        # Near midnight (00:00 - 00:59): bare HH:MM can be ambiguous or from yesterday late night
        if now.hour == 0:
            if hour >= 23:
                return ParsedTimeResult(
                    dt=dt - timedelta(days=1),
                    is_today=False,
                    uncertain=True,
                    reason="bare_hhmm_23_after_midnight",
                )
            if dt > now + timedelta(minutes=2):
                return ParsedTimeResult(
                    dt=dt - timedelta(days=1),
                    is_today=False,
                    uncertain=True,
                    reason="bare_hhmm_future_after_midnight",
                )
            return ParsedTimeResult(dt=dt, is_today=True, uncertain=False, reason="bare_hhmm_today")

        if now.hour == 23 and now.minute >= 55 and hour == 0:
            return ParsedTimeResult(dt=dt, is_today=False, uncertain=True, reason="bare_hhmm_clock_skew")

        # Outside midnight hour, bare HH:MM in Douyin means today
        return ParsedTimeResult(dt=dt, is_today=True, reason="bare_hhmm")

    if _RE_WEEKDAY.match(text):
        return ParsedTimeResult(dt=None, is_today=False, reason="weekday")

    m = _RE_CN_MONTH_DAY.match(text)
    if m:
        year = int(m.group(1)) if m.group(1) else now.year
        month, day = int(m.group(2)), int(m.group(3))
        hour = int(m.group(4)) if m.group(4) else 12
        minute = int(m.group(5)) if m.group(5) else 0
        try:
            dt = datetime(year, month, day, hour, minute)
            return ParsedTimeResult(dt=dt, is_today=dt.date() == now.date(), reason="cn_date")
        except ValueError:
            return ParsedTimeResult(dt=None, is_today=False, reason="invalid_cn_date")

    m = _RE_ISO_DATE.match(text)
    if m:
        year, month, day = int(m.group(1)), int(m.group(2)), int(m.group(3))
        hour = int(m.group(4)) if m.group(4) else 12
        minute = int(m.group(5)) if m.group(5) else 0
        try:
            dt = datetime(year, month, day, hour, minute)
            return ParsedTimeResult(dt=dt, is_today=dt.date() == now.date(), reason="iso_date")
        except ValueError:
            return ParsedTimeResult(dt=None, is_today=False, reason="invalid_iso_date")

    m = _RE_SHORT_DATE.match(text)
    if m:
        month, day = int(m.group(1)), int(m.group(2))
        hour = int(m.group(3)) if m.group(3) else 12
        minute = int(m.group(4)) if m.group(4) else 0
        try:
            dt = datetime(now.year, month, day, hour, minute)
            return ParsedTimeResult(dt=dt, is_today=dt.date() == now.date(), reason="short_date")
        except ValueError:
            return ParsedTimeResult(dt=None, is_today=False, reason="invalid_short_date")

    return ParsedTimeResult(dt=None, is_today=False, reason="unrecognized")


def _safe_replace_time(base: datetime, hour: int, minute: int) -> datetime | None:
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return None
    return base.replace(hour=hour, minute=minute, second=0, microsecond=0)
