"""The last record of a tool call that is rate-limited, cancelled or not written."""

import asyncio
from collections.abc import Mapping
from dataclasses import dataclass, field

import pytest

from mcp_gateway.gateway_errors import RateLimitedError
from mcp_gateway.gateway_types import CallRecord, ToolCallResult
from mcp_gateway.handle_mcp_request import handle_mcp_request
from tests.made_up_parts import (
    A_COMPLETE_RESULT,
    KEY_OF_AGENT_FOR_ALICE,
    MadeUpGateway,
    MadeUpToolServer,
    RecordingCallRecorder,
    RecordingRateLimiter,
    mcp_request,
)


@dataclass
class RecorderThatCanOnlyWriteAllowed(RecordingCallRecorder):
    async def record(self, call: CallRecord) -> None:
        if call.outcome != "allowed":
            raise RuntimeError("the made-up call recorder was told to fail")
        self.records.append(call)


async def test_when_a_calls_last_record_cannot_be_written_the_result_is_returned() -> (
    None
):
    gateway = MadeUpGateway(
        recorder=RecorderThatCanOnlyWriteAllowed(),
    )

    response = await handle_mcp_request(
        gateway.parts,
        KEY_OF_AGENT_FOR_ALICE,
        *mcp_request("tools/call", name="notes__get_note"),
    )

    assert response["result"] == A_COMPLETE_RESULT.body
    assert len(gateway.notes.calls) == 1
    assert [record.outcome for record in gateway.recorder.records] == ["allowed"]


async def test_a_rate_limited_call_reaches_no_server_and_its_record_names_the_tool() -> (
    None
):
    gateway = MadeUpGateway(rate_limiter=RecordingRateLimiter(allows=False))

    with pytest.raises(RateLimitedError):
        await handle_mcp_request(
            gateway.parts,
            KEY_OF_AGENT_FOR_ALICE,
            *mcp_request("tools/call", name="notes__get_note"),
        )

    assert gateway.access.asked_about == []
    assert gateway.notes.calls == []
    [record] = gateway.recorder.records
    assert (record.outcome, record.server_name, record.tool_name) == (
        "rate_limited",
        "notes",
        "get_note",
    )


@dataclass
class ToolServerThatDoesNotAnswer(MadeUpToolServer):
    reached: asyncio.Event = field(default_factory=asyncio.Event)

    async def call_tool(
        self,
        tool_name: str,
        params: Mapping[str, object],
        param_headers: Mapping[str, str],
        credential: str | None,
    ) -> ToolCallResult:
        self.reached.set()
        await asyncio.Event().wait()
        return self.result


async def test_a_call_cancelled_while_its_server_answers_is_recorded_as_cancelled() -> (
    None
):
    notes = ToolServerThatDoesNotAnswer()
    gateway = MadeUpGateway(notes=notes)
    call = asyncio.create_task(
        handle_mcp_request(
            gateway.parts,
            KEY_OF_AGENT_FOR_ALICE,
            *mcp_request("tools/call", name="notes__get_note"),
        )
    )
    await notes.reached.wait()

    call.cancel()
    with pytest.raises(asyncio.CancelledError):
        await call

    allowed, last = gateway.recorder.records
    assert (allowed.outcome, last.outcome) == ("allowed", "cancelled")
    assert (last.request_id, last.tool_name) == (allowed.request_id, "get_note")
