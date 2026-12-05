"""The built clock: the machine's monotonic clock and its time of day."""

import time
from datetime import UTC, datetime


class SystemClock:
    def now(self) -> float:
        """Return seconds that only count up, whatever the time of day is set to."""
        return time.monotonic()

    def utc_now(self) -> datetime:
        """Return the time of day in UTC."""
        return datetime.now(UTC)
