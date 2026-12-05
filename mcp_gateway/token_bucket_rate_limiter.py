"""A rate limiter that keeps one token bucket per caller, in memory."""

from mcp_gateway.gateway_types import Caller
from mcp_gateway.swap_points import Clock


class TokenBucketRateLimiter:
    """Allows `burst` requests at once and gives back `per_second` each second."""

    def __init__(self, burst: int, per_second: float, clock: Clock) -> None:
        self._burst = burst
        self._per_second = per_second
        self._clock = clock
        # By caller: the requests the bucket held, and when that was worked out.
        self._buckets: dict[Caller, tuple[float, float]] = {}

    async def allow(self, caller: Caller) -> bool:
        """Take one request from the caller's bucket, or say that it holds none."""
        now = self._clock.now()
        held, at = self._buckets.get(caller, (float(self._burst), now))
        held = min(float(self._burst), held + (now - at) * self._per_second)
        # Not handled: at the exact instant a request is due back, rounding can leave
        # the bucket just under one and refuse it. It is allowed a moment later.
        if held < 1:
            # The bucket is left as it was, so retries do not round the refill down.
            return False
        self._buckets[caller] = (held - 1, now)
        return True
