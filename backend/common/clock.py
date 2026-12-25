"""The only place that reads the time. Every time rule calls clock.now()."""

from contextlib import contextmanager
from datetime import datetime, timezone

_frozen_at: datetime | None = None


def now() -> datetime:
    return _frozen_at or datetime.now(timezone.utc)


@contextmanager
def frozen(at: datetime):
    """Fix the time for the whole process, including other threads."""
    global _frozen_at
    if at.tzinfo is None:
        raise ValueError("The clock needs a time with a time zone")
    previous, _frozen_at = _frozen_at, at
    try:
        yield
    finally:
        _frozen_at = previous
