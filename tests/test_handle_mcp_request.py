"""The request handler with made-up parts: rules 1, 2 (one record), 3, 15, 23 and 25."""

from dataclasses import dataclass, replace

import pytest

from mcp_gateway.gateway_errors import (
    GatewayError,
    HeaderMismatchError,
    InvalidGatewayKeyError,
    InvalidJsonError,
    RateLimitedError,
    UnknownMethodError,
)
from mcp_gateway.gateway_types import Caller, CallRecord
from mcp_gateway.handle_mcp_request import handle_mcp_request
from mcp_gateway.swap_points import GatewayParts
from tests.made_up_parts import (
    AGENT_FOR_ALICE,
    KEY_OF_AGENT_FOR_ALICE,
    KEY_OF_AGENT_FOR_NOBODY,
    MadeUpGateway,
    RecordingCallRecorder,
    RecordingRateLimiter,
    SettableClock,
    mcp_request,
)


@pytest.mark.parametrize("gateway_key", [None, "", "a-key-nobody-has"])
@pytest.mark.parametrize("raw_body", [mcp_request()[1], b"not json"])
async def test_a_missing_or_unknown_key_is_refused_whatever_the_body_and_reaches_no_part(
    gateway_key: str | None, raw_body: bytes
) -> None:
    gateway = MadeUpGateway()
    headers, _ = mcp_request()

    with pytest.raises(InvalidGatewayKeyError) as refused:
        await handle_mcp_request(gateway.parts, gateway_key, headers, raw_body)

    assert (refused.value.status, refused.value.request_id) == (401, None)
    assert gateway.rate_limiter.asked_for == []
    assert gateway.recorder.records == []


async def test_server_discover_is_answered_on_made_up_parts_and_writes_one_record() -> (
    None
):
    gateway = MadeUpGateway()

    response = await handle_mcp_request(
        gateway.parts, KEY_OF_AGENT_FOR_ALICE, *mcp_request(request_id="discover-1")
    )

    assert response == {
        "jsonrpc": "2.0",
        "id": "discover-1",
        "result": {
            "resultType": "complete",
            "supportedVersions": ["2026-07-28"],
            "capabilities": {"tools": {}},
            "ttlMs": 3_600_000,
            "cacheScope": "public",
        },
    }
    [record] = gateway.recorder.records
    assert record.request_id
    assert record == CallRecord(
        at="2026-12-04T10:30:00Z",  # the made-up clock's time of day
        request_id=record.request_id,
        agent="support-agent",
        person="alice",
        method="server/discover",
        server_name="",
        tool_name="",
        outcome="ok",
        duration_ms=0,
    )
    assert gateway.rate_limiter.asked_for == [AGENT_FOR_ALICE]


async def test_the_record_of_an_agent_that_acts_for_nobody_holds_an_empty_person() -> (
    None
):
    gateway = MadeUpGateway()

    await handle_mcp_request(gateway.parts, KEY_OF_AGENT_FOR_NOBODY, *mcp_request())

    [record] = gateway.recorder.records
    assert (record.agent, record.person) == ("report-agent", "")


@pytest.mark.parametrize("method", ["resources/list", "initialize", "tools/delete"])
async def test_a_method_the_gateway_does_not_answer_is_refused_with_one_record(
    method: str,
) -> None:
    gateway = MadeUpGateway()

    with pytest.raises(UnknownMethodError) as refused:
        await handle_mcp_request(
            gateway.parts, KEY_OF_AGENT_FOR_ALICE, *mcp_request(method)
        )

    assert (refused.value.status, refused.value.code) == (404, -32601)
    assert refused.value.request_id == 7
    [record] = gateway.recorder.records
    assert (record.outcome, record.method) == ("unknown_method", method)
    assert (record.agent, record.person) == ("support-agent", "alice")


async def test_a_body_that_is_not_json_is_refused_with_one_record_and_no_method() -> None:
    gateway = MadeUpGateway()
    headers, _ = mcp_request()

    with pytest.raises(InvalidJsonError):
        await handle_mcp_request(
            gateway.parts, KEY_OF_AGENT_FOR_ALICE, headers, b"not json"
        )

    [record] = gateway.recorder.records
    assert (record.outcome, record.method) == ("invalid_request", "")
    assert (record.agent, record.person) == ("support-agent", "alice")


async def test_headers_that_disagree_with_the_body_are_refused_before_the_limit() -> None:
    gateway = MadeUpGateway()
    headers, raw_body = mcp_request()
    headers["Mcp-Method"] = "tools/list"

    with pytest.raises(HeaderMismatchError) as refused:
        await handle_mcp_request(gateway.parts, KEY_OF_AGENT_FOR_ALICE, headers, raw_body)

    assert refused.value.request_id == 7
    assert gateway.rate_limiter.asked_for == []
    assert [record.outcome for record in gateway.recorder.records] == ["invalid_request"]


@pytest.mark.parametrize("method", ["server/discover", "resources/list"])
async def test_a_rate_limited_request_is_refused_with_one_record(method: str) -> None:
    gateway = MadeUpGateway(rate_limiter=RecordingRateLimiter(allows=False))

    with pytest.raises(RateLimitedError) as refused:
        await handle_mcp_request(
            gateway.parts, KEY_OF_AGENT_FOR_ALICE, *mcp_request(method)
        )

    assert (refused.value.status, refused.value.request_id) == (429, 7)
    [record] = gateway.recorder.records
    assert (record.outcome, record.method) == ("rate_limited", method)


async def test_when_the_record_cannot_be_written_the_caller_still_gets_the_response() -> (
    None
):
    gateway = MadeUpGateway(recorder=RecordingCallRecorder(fails=True))

    response = await handle_mcp_request(
        gateway.parts, KEY_OF_AGENT_FOR_ALICE, *mcp_request()
    )

    assert response["id"] == 7
    assert "result" in response


async def test_when_the_record_cannot_be_written_the_caller_still_gets_the_refusal() -> (
    None
):
    gateway = MadeUpGateway(recorder=RecordingCallRecorder(fails=True))

    with pytest.raises(UnknownMethodError):
        await handle_mcp_request(
            gateway.parts, KEY_OF_AGENT_FOR_ALICE, *mcp_request("resources/list")
        )


@dataclass
class RateLimiterThatTakesTime:
    clock: SettableClock
    seconds: float

    async def allow(self, caller: Caller) -> bool:
        self.clock.time += self.seconds
        return True


async def test_the_record_holds_how_long_the_request_took_in_milliseconds() -> None:
    gateway = MadeUpGateway()
    slow = RateLimiterThatTakesTime(gateway.clock, seconds=0.25)
    parts: GatewayParts = replace(gateway.parts, rate_limiter=slow)

    await handle_mcp_request(parts, KEY_OF_AGENT_FOR_ALICE, *mcp_request())

    [record] = gateway.recorder.records
    assert record.duration_ms == 250


@dataclass
class CallerDirectoryThatTakesTime:
    clock: SettableClock
    seconds: float

    async def find_caller(self, gateway_key: str) -> Caller | None:
        self.clock.time += self.seconds
        return AGENT_FOR_ALICE


async def test_the_time_a_request_took_counts_the_search_for_its_caller() -> None:
    gateway = MadeUpGateway()
    slow = CallerDirectoryThatTakesTime(gateway.clock, seconds=0.5)
    parts = replace(gateway.parts, callers=slow)

    await handle_mcp_request(parts, KEY_OF_AGENT_FOR_ALICE, *mcp_request())

    [record] = gateway.recorder.records
    assert record.duration_ms == 500


class RateLimiterThatBreaks:
    async def allow(self, caller: Caller) -> bool:
        raise RuntimeError("the made-up rate limiter was told to break")


async def test_an_error_the_gateway_did_not_expect_still_writes_one_record() -> None:
    gateway = MadeUpGateway()
    parts = replace(gateway.parts, rate_limiter=RateLimiterThatBreaks())

    with pytest.raises(RuntimeError):
        await handle_mcp_request(parts, KEY_OF_AGENT_FOR_ALICE, *mcp_request())

    [record] = gateway.recorder.records
    assert (record.outcome, record.method) == ("gateway_failed", "server/discover")


# Build steps 5 and 6 replace this test with the tests of the two methods.
@pytest.mark.parametrize(
    ("method", "request_of_method"),
    [
        ("tools/list", mcp_request("tools/list")),
        ("tools/call", mcp_request("tools/call", name="notes__search_notes")),
    ],
)
async def test_a_tool_method_that_is_not_built_yet_fails_and_is_not_taken_as_unknown(
    method: str, request_of_method: tuple[dict[str, str], bytes]
) -> None:
    gateway = MadeUpGateway()

    with pytest.raises(NotImplementedError) as failed:
        await handle_mcp_request(
            gateway.parts, KEY_OF_AGENT_FOR_ALICE, *request_of_method
        )

    assert not isinstance(failed.value, GatewayError)
    [record] = gateway.recorder.records
    assert (record.outcome, record.method) == ("gateway_failed", method)


async def test_each_request_gets_a_request_id_of_its_own() -> None:
    gateway = MadeUpGateway()

    for _ in range(2):
        await handle_mcp_request(gateway.parts, KEY_OF_AGENT_FOR_ALICE, *mcp_request())

    first, second = gateway.recorder.records
    assert first.request_id != second.request_id
