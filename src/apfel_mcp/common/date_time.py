"""Calendar dates and timezone conversions using the host clock and zoneinfo."""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

_DAYS = {"yesterday": -1, "today": 0, "tomorrow": 1}
# Keep the accepted syntax identical on Python 3.10 and later. An offset
# identifies one instant even when the clocks go back and an hour repeats.
_TIMESTAMP = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}[T ][0-9]{2}:[0-9]{2}(?::[0-9]{2})?"
    r"(?:Z|[+-][0-9]{2}:[0-5][0-9])"
)


def format_datetime(when: str, zone: str | None, *, now: datetime | None = None) -> str:
    """Default clock queries to local time. Timestamp conversions require a destination."""
    key = when.lower()
    if key in _DAYS or key == "now":
        if zone is None:
            zone = "local"
        instant = now if now is not None else datetime.now(timezone.utc)
    elif _TIMESTAMP.fullmatch(when):
        try:
            instant = datetime.fromisoformat(when.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError("Invalid calendar date, clock time or UTC offset.") from exc
        if zone is None:
            raise ValueError(
                "Missing 'timezone'. Retry with the requested IANA zone or 'local' for local time."
            )
    else:
        raise ValueError(
            "Use now, today, yesterday, tomorrow or an ISO timestamp with an offset, "
            "such as 2025-01-02T15:00Z."
        )

    try:
        target = None if zone == "local" else ZoneInfo(zone)
    except (ZoneInfoNotFoundError, ValueError, OSError) as exc:
        raise ValueError("Use an installed IANA timezone such as Europe/Paris or UTC.") from exc

    try:
        converted = instant.astimezone(target)
        if key in _DAYS:
            # Calendar days can be 23 or 25 hours. Shift the date after conversion.
            day = converted.date() + timedelta(days=_DAYS[key])
            return f"{day.isoformat()} [{zone}]"
        return f"{converted.isoformat(timespec='seconds')} [{zone}]"
    except (OverflowError, OSError, ValueError) as exc:
        raise ValueError("Date outside the supported range in this timezone.") from exc
