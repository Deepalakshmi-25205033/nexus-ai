"""Fixed-format UTC timestamps so evidence windows compare in SQL."""

from datetime import datetime, timedelta, timezone


def parse_timestamp(value):
    """Parse an ISO-8601 UTC timestamp that ends with Z."""
    text = str(value).strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    parsed = datetime.fromisoformat(text)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def format_timestamp(value):
    """Format a datetime as YYYY-MM-DDTHH:MM:SSZ."""
    utc_value = value.astimezone(timezone.utc).replace(microsecond=0)
    return utc_value.strftime("%Y-%m-%dT%H:%M:%SZ")


def shift_timestamp(value, minutes):
    """Return a UTC timestamp shifted by the given number of minutes."""
    return format_timestamp(parse_timestamp(value) + timedelta(minutes=minutes))


def now_timestamp():
    """Current time in the same UTC format used by stored evidence."""
    return format_timestamp(datetime.now(timezone.utc))
