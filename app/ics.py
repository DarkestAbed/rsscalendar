"""Fetch remote .ics calendars (with optional basic auth) and parse them into a
flat list of upcoming occurrences, expanding recurring events."""
from __future__ import annotations

from datetime import date, datetime, timezone

import httpx
import icalendar
import recurring_ical_events


def _to_aware(dt: datetime | date) -> datetime:
    """Normalise a date/datetime to a tz-aware UTC datetime."""
    if isinstance(dt, datetime):
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    # all-day event: dt is a date
    return datetime(dt.year, dt.month, dt.day, tzinfo=timezone.utc)


def _to_iso(dt: datetime | date | None) -> str | None:
    if dt is None:
        return None
    return _to_aware(dt).isoformat()


def fetch_ics(
    url: str, username: str | None = None, password: str | None = None, timeout: float = 20.0
) -> str:
    """Download raw ICS text. Raises httpx.HTTPStatusError on non-2xx."""
    auth = httpx.BasicAuth(username, password) if username else None
    r = httpx.get(url, auth=auth, timeout=timeout, follow_redirects=True)
    r.raise_for_status()
    return r.text


def parse_events(ics_text: str, start: datetime, end: datetime) -> list[dict]:
    """Parse ICS text and return occurrences between [start, end].

    Recurring events are expanded into individual occurrences by
    recurring_ical_events. Each returned dict is ready for storage.
    """
    cal = icalendar.Calendar.from_ical(ics_text)
    occurrences = recurring_ical_events.of(cal).between(start, end)
    out: list[dict] = []
    for e in occurrences:
        uid = str(e.get("UID") or e.get("SUMMARY") or "(untitled)")
        summary = str(e.get("SUMMARY") or "(no title)")
        description = str(e.get("DESCRIPTION") or "")
        location = str(e.get("LOCATION") or "")
        start_dt = e.get("DTSTART")
        end_dt = e.get("DTEND")
        out.append(
            {
                "uid": uid,
                "summary": summary,
                "description": description,
                "location": location,
                "start_dt": _to_iso(start_dt.dt) if start_dt else None,
                "end_dt": _to_iso(end_dt.dt) if end_dt else None,
                "url": str(e.get("URL") or "") if e.get("URL") else None,
            }
        )
    # drop entries without a start date (malformed)
    return [e for e in out if e["start_dt"]]