"""The token bucket rate limiter on a clock the test sets: rule 21."""

from dataclasses import replace

import pytest

from mcp_gateway.gateway_errors import RateLimitedError
from mcp_gateway.handle_mcp_request import handle_mcp_request
from mcp_gateway.token_bucket_rate_limiter import TokenBucketRateLimiter
from tests.made_up_parts import (
    AGENT_FOR_ALICE,
    AGENT_FOR_BOB,
    AGENT_FOR_NOBODY,
    KEY_OF_AGENT_FOR_ALICE,
    KEY_OF_AGENT_FOR_BOB,
    MadeUpGateway,
    SettableClock,
    mcp_request,
)


async def test_a_bucket_starts_full_at_the_burst_and_refuses_the_next_request() -> None:
    limiter = TokenBucketRateLimiter(burst=3, per_second=2.0, clock=SettableClock())

    answers = [await limiter.allow(AGENT_FOR_ALICE) for _ in range(4)]

    assert answers == [True, True, True, False]


async def test_a_bucket_gains_per_second_requests_for_each_second_on_the_clock() -> None:
    clock = SettableClock()
    limiter = TokenBucketRateLimiter(burst=5, per_second=2.0, clock=clock)
    for _ in range(5):
        assert await limiter.allow(AGENT_FOR_ALICE)

    clock.time += 1.0
    answers = [await limiter.allow(AGENT_FOR_ALICE) for _ in range(3)]

    assert answers == [True, True, False]


async def test_a_bucket_left_alone_for_a_long_time_holds_no_more_than_the_burst() -> None:
    clock = SettableClock()
    limiter = TokenBucketRateLimiter(burst=2, per_second=1.0, clock=clock)
    assert await limiter.allow(AGENT_FOR_ALICE)

    clock.time += 3600.0
    answers = [await limiter.allow(AGENT_FOR_ALICE) for _ in range(3)]

    assert answers == [True, True, False]


async def test_a_refused_request_takes_nothing_from_the_bucket() -> None:
    clock = SettableClock()
    limiter = TokenBucketRateLimiter(burst=1, per_second=2.0, clock=clock)
    assert await limiter.allow(AGENT_FOR_ALICE)

    clock.time += 0.25
    assert not await limiter.allow(AGENT_FOR_ALICE)
    clock.time += 0.25

    assert await limiter.allow(AGENT_FOR_ALICE)
    assert not await limiter.allow(AGENT_FOR_ALICE)


async def test_one_callers_requests_do_not_use_another_callers_bucket() -> None:
    limiter = TokenBucketRateLimiter(burst=1, per_second=1.0, clock=SettableClock())
    assert await limiter.allow(AGENT_FOR_ALICE)
    assert not await limiter.allow(AGENT_FOR_ALICE)

    # The same agent acting for another person is another caller.
    assert await limiter.allow(AGENT_FOR_BOB)
    assert await limiter.allow(AGENT_FOR_NOBODY)


async def test_a_caller_over_its_limit_gets_429_and_another_caller_is_answered() -> None:
    gateway = MadeUpGateway()
    limiter = TokenBucketRateLimiter(burst=1, per_second=1.0, clock=gateway.clock)
    parts = replace(gateway.parts, rate_limiter=limiter)
    a_call = mcp_request("tools/call", name="notes__get_note")
    await handle_mcp_request(parts, KEY_OF_AGENT_FOR_ALICE, *a_call)

    with pytest.raises(RateLimitedError) as refused:
        await handle_mcp_request(parts, KEY_OF_AGENT_FOR_ALICE, *a_call)
    await handle_mcp_request(parts, KEY_OF_AGENT_FOR_BOB, *a_call)

    assert refused.value.status == 429
    # One call for alice and one for bob: the refused request reached no server.
    assert len(gateway.notes.calls) == 2
    assert len(gateway.notes.listed_with) == 2
    assert [record.outcome for record in gateway.recorder.records] == [
        "allowed",
        "ok",
        "rate_limited",
        "allowed",
        "ok",
    ]
