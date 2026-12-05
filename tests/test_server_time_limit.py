"""The time limit per server, on a call and on a list: rule 20."""

import asyncio
import logging
from collections.abc import Mapping
from dataclasses import dataclass

import pytest

from mcp_gateway.gateway_errors import ServerTimeoutError
from mcp_gateway.gateway_types import ToolCallResult, ToolList
from mcp_gateway.handle_mcp_request import handle_mcp_request
from tests.made_up_parts import (
    A_COMPLETE_RESULT,
    KEY_OF_AGENT_FOR_ALICE,
    CallTheServerGot,
    MadeUpGateway,
    MadeUpToolServer,
    mcp_request,
)


@dataclass
class ToolServerThatMayNotAnswer(MadeUpToolServer):
    """Notes what it was asked, and does not answer a list, a call or either."""

    answers_a_list: bool = True
    answers_a_call: bool = True
    waits_before_a_list: float = 0.0  # seconds
    waits_before_a_call: float = 0.0

    async def list_tools(self, credential: str | None) -> ToolList:
        if not self.answers_a_list:
            self.listed_with.append(credential)
            await asyncio.Event().wait()
        # With no wait there is no yield either: under a limit of a millisecond, a
        # slow machine could run out of time at the yield.
        if self.waits_before_a_list:
            await asyncio.sleep(self.waits_before_a_list)
        return await super().list_tools(credential)

    async def call_tool(
        self,
        tool_name: str,
        params: Mapping[str, object],
        param_headers: Mapping[str, str],
        credential: str | None,
    ) -> ToolCallResult:
        if not self.answers_a_call:
            self.calls.append(
                CallTheServerGot(tool_name, params, param_headers, credential)
            )
            await asyncio.Event().wait()
        if self.waits_before_a_call:
            await asyncio.sleep(self.waits_before_a_call)
        return await super().call_tool(tool_name, params, param_headers, credential)


THE_TESTS_OWN_LIMIT = 5.0  # seconds, longer than every server limit a test waits out


async def answer_within_the_tests_own_limit(
    gateway: MadeUpGateway, headers: Mapping[str, str], raw_body: bytes
) -> Mapping[str, object]:
    """Answer one request of the agent for alice, or fail if the handler hangs."""
    # A handler that lost its time limit would wait on a made-up server for ever.
    # This limit ends the test with a TimeoutError, which is not the gateway's
    # ServerTimeoutError, so the test fails and the run goes on.
    async with asyncio.timeout(THE_TESTS_OWN_LIMIT):
        return await handle_mcp_request(
            gateway.parts, KEY_OF_AGENT_FOR_ALICE, headers, raw_body
        )


async def names_listed(gateway: MadeUpGateway) -> list[str]:
    response = await answer_within_the_tests_own_limit(
        gateway, *mcp_request("tools/list")
    )
    result = response["result"]
    assert isinstance(result, Mapping)
    return [tool["name"] for tool in result["tools"]]


async def test_a_call_its_server_does_not_answer_in_time_gets_504_and_two_records() -> (
    None
):
    notes = ToolServerThatMayNotAnswer(answers_a_call=False, timeout_seconds=0.001)
    gateway = MadeUpGateway(notes=notes)

    with pytest.raises(ServerTimeoutError) as timed_out:
        await answer_within_the_tests_own_limit(
            gateway,
            *mcp_request("tools/call", request_id=7, name="notes__get_note"),
        )

    assert (timed_out.value.status, timed_out.value.request_id) == (504, 7)
    # Sent once: a call that timed out is not sent again.
    assert len(notes.calls) == 1
    allowed, last = gateway.recorder.records
    assert (allowed.outcome, last.outcome) == ("allowed", "server_timeout")
    assert (last.request_id, last.server_name, last.tool_name) == (
        allowed.request_id,
        "notes",
        "get_note",
    )


async def test_a_call_whose_list_read_is_not_answered_in_time_is_not_sent() -> None:
    notes = ToolServerThatMayNotAnswer(
        answers_a_list=False, timeout_seconds=0.001, seconds_to_live=30.0
    )
    gateway = MadeUpGateway(notes=notes)
    a_call = mcp_request("tools/call", name="notes__get_note")

    with pytest.raises(ServerTimeoutError) as timed_out:
        await answer_within_the_tests_own_limit(gateway, *a_call)
    with pytest.raises(ServerTimeoutError):
        await answer_within_the_tests_own_limit(gateway, *a_call)

    assert timed_out.value.status == 504
    assert notes.calls == []
    # No `allowed` record, and the second request read the list again: none was kept.
    assert [record.outcome for record in gateway.recorder.records] == [
        "server_timeout",
        "server_timeout",
    ]
    assert len(notes.listed_with) == 2


async def test_a_server_that_does_not_answer_a_list_in_time_is_left_out_of_it(
    caplog: pytest.LogCaptureFixture,
) -> None:
    glossary = ToolServerThatMayNotAnswer(answers_a_list=False, timeout_seconds=0.001)
    gateway = MadeUpGateway(glossary=glossary)

    with caplog.at_level(logging.ERROR):
        names = await names_listed(gateway)

    assert names == ["notes__search_notes", "notes__get_note"]
    assert any("glossary" in record.getMessage() for record in caplog.records)
    assert [record.outcome for record in gateway.recorder.records] == ["ok"]


async def test_each_server_is_held_to_its_own_time_limit() -> None:
    # The glossary takes longer than the limit of notes and stays within its own.
    gateway = MadeUpGateway(
        notes=MadeUpToolServer(timeout_seconds=0.001),
        glossary=ToolServerThatMayNotAnswer(
            waits_before_a_list=0.01, timeout_seconds=30.0
        ),
    )

    names = await names_listed(gateway)

    assert names == [
        "glossary__look_up_term",
        "notes__search_notes",
        "notes__get_note",
    ]


async def test_a_call_and_the_list_read_of_its_approval_check_each_get_the_limit() -> (
    None
):
    # Each wait is within the limit, and the two together are over it. The waits are
    # real time, with room for a slow machine.
    notes = ToolServerThatMayNotAnswer(
        waits_before_a_list=0.3, waits_before_a_call=0.3, timeout_seconds=0.5
    )
    gateway = MadeUpGateway(notes=notes)

    response = await answer_within_the_tests_own_limit(
        gateway,
        *mcp_request("tools/call", name="notes__get_note"),
    )

    assert response["result"] == A_COMPLETE_RESULT.body
    assert (len(notes.listed_with), len(notes.calls)) == (1, 1)


@dataclass
class ToolServerWhoseCleanupFails(MadeUpToolServer):
    async def call_tool(
        self,
        tool_name: str,
        params: Mapping[str, object],
        param_headers: Mapping[str, str],
        credential: str | None,
    ) -> ToolCallResult:
        try:
            await asyncio.Event().wait()
        finally:
            raise OSError("the made-up connection could not be closed")


async def test_an_error_a_server_raises_after_its_time_limit_counts_as_the_timeout() -> (
    None
):
    gateway = MadeUpGateway(notes=ToolServerWhoseCleanupFails(timeout_seconds=0.001))

    with pytest.raises(ServerTimeoutError):
        await answer_within_the_tests_own_limit(
            gateway,
            *mcp_request("tools/call", name="notes__get_note"),
        )

    assert gateway.recorder.records[-1].outcome == "server_timeout"


async def test_a_timeout_error_a_server_raises_itself_is_not_the_time_limit() -> None:
    gateway = MadeUpGateway(notes=MadeUpToolServer(fails_with=TimeoutError()))

    with pytest.raises(TimeoutError) as raised:
        await answer_within_the_tests_own_limit(
            gateway,
            *mcp_request("tools/call", name="notes__get_note"),
        )

    assert not isinstance(raised.value, ServerTimeoutError)
    assert gateway.recorder.records[-1].outcome == "gateway_failed"
