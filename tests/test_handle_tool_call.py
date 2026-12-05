"""A tool call with made-up parts: rules 2, 4 (calls), 7, 9, 10, 12, 14, 16 and 17."""

from collections.abc import Mapping
from dataclasses import dataclass, field

import pytest

from mcp_gateway.gateway_errors import (
    CallNotRecordedError,
    GatewayError,
    ServerFailedError,
    ServerTimeoutError,
    UnknownToolError,
)
from mcp_gateway.gateway_types import CallRecord, Outcome, ToolCallResult
from mcp_gateway.handle_mcp_request import handle_mcp_request
from tests.made_up_parts import (
    AGENT_FOR_ALICE,
    KEY_OF_AGENT_FOR_ALICE,
    KEY_OF_AGENT_FOR_BOB,
    KEY_OF_AGENT_FOR_NOBODY,
    TEXT_OF_A_RECORDER_ERROR,
    CallTheServerGot,
    MadeUpAccessPolicy,
    MadeUpGateway,
    MadeUpToolServer,
    RecordingCallRecorder,
    mcp_request,
)

PRIVATE_ARGUMENT = "the-text-only-the-caller-wrote"
PRIVATE_RESULT = "the-text-only-the-server-wrote"
META = {
    "io.modelcontextprotocol/protocolVersion": "2026-07-28",
    "io.modelcontextprotocol/clientCapabilities": {},
}


def result_with_text(**fields: object) -> ToolCallResult:
    body = {"content": [{"type": "text", "text": PRIVATE_RESULT}]} | fields
    if body.get("resultType") == "input_required":
        return ToolCallResult(body=body, kind="input_required")
    return ToolCallResult(
        body=body, kind="tool_error" if "isError" in body else "complete"
    )


def answer_of(error: GatewayError) -> tuple[object, ...]:
    """Return everything of an error that reaches the caller."""
    return (type(error), error.status, error.code, error.message, error.data)


async def test_a_granted_call_reaches_its_server_and_its_result_comes_back_unread() -> (
    None
):
    gateway = MadeUpGateway(notes=MadeUpToolServer(result=result_with_text()))
    headers, raw_body = mcp_request(
        "tools/call",
        request_id="call-1",
        name="notes__search_notes",
        arguments={"query": PRIVATE_ARGUMENT, "region": "eu"},
    )
    headers["Mcp-Param-Region"] = "eu"
    # What the endpoint read the gateway key from. It must stay with the gateway.
    headers["Authorization"] = f"Bearer {KEY_OF_AGENT_FOR_ALICE}"

    response = await handle_mcp_request(
        gateway.parts, KEY_OF_AGENT_FOR_ALICE, headers, raw_body
    )

    assert response == {
        "jsonrpc": "2.0",
        "id": "call-1",
        "result": {"content": [{"type": "text", "text": PRIVATE_RESULT}]},
    }
    assert gateway.notes.calls == [
        CallTheServerGot(
            tool_name="search_notes",
            params={
                "name": "search_notes",
                "arguments": {"query": PRIVATE_ARGUMENT, "region": "eu"},
                "_meta": META,
            },
            param_headers={"Mcp-Param-Region": "eu"},
            credential="notes-token-of-alice",
        )
    ]
    assert gateway.glossary.calls == []


async def test_a_call_writes_an_allowed_record_and_a_last_record_with_one_id() -> None:
    gateway = MadeUpGateway()

    await handle_mcp_request(
        gateway.parts,
        KEY_OF_AGENT_FOR_ALICE,
        *mcp_request("tools/call", name="notes__get_note"),
    )

    allowed, last = gateway.recorder.records
    assert allowed.request_id
    assert allowed == CallRecord(
        at="2026-12-04T10:30:00Z",  # the made-up clock's time of day
        request_id=allowed.request_id,
        agent="support-agent",
        person="alice",
        method="tools/call",
        server_name="notes",
        tool_name="get_note",
        outcome="allowed",
        duration_ms=0,
    )
    assert last == CallRecord(
        at="2026-12-04T10:30:00Z",
        request_id=allowed.request_id,
        agent="support-agent",
        person="alice",
        method="tools/call",
        server_name="notes",
        tool_name="get_note",
        outcome="ok",
        duration_ms=0,
    )


@dataclass
class ToolServerThatReadsTheRecords(MadeUpToolServer):
    recorder: RecordingCallRecorder = field(default_factory=RecordingCallRecorder)
    outcomes_on_record_at_the_call: list[Outcome] = field(default_factory=list)

    async def call_tool(
        self,
        tool_name: str,
        params: Mapping[str, object],
        param_headers: Mapping[str, str],
        credential: str | None,
    ) -> ToolCallResult:
        self.outcomes_on_record_at_the_call = [
            record.outcome for record in self.recorder.records
        ]
        return self.result


async def test_the_allowed_record_is_written_before_the_server_is_reached() -> None:
    recorder = RecordingCallRecorder()
    notes = ToolServerThatReadsTheRecords(recorder=recorder)
    gateway = MadeUpGateway(notes=notes, recorder=recorder)

    await handle_mcp_request(
        gateway.parts,
        KEY_OF_AGENT_FOR_ALICE,
        *mcp_request("tools/call", name="notes__get_note"),
    )

    assert notes.outcomes_on_record_at_the_call == ["allowed"]


async def test_each_call_carries_the_credential_of_its_own_callers_grant() -> None:
    gateway = MadeUpGateway()
    headers, raw_body = mcp_request("tools/call", name="glossary__look_up_term")

    await handle_mcp_request(gateway.parts, KEY_OF_AGENT_FOR_ALICE, headers, raw_body)
    await handle_mcp_request(gateway.parts, KEY_OF_AGENT_FOR_NOBODY, headers, raw_body)

    assert [call.credential for call in gateway.glossary.calls] == [
        "glossary-token-of-alice",
        "glossary-token-of-report-agent",
    ]
    for gateway_key in (KEY_OF_AGENT_FOR_ALICE, KEY_OF_AGENT_FOR_NOBODY):
        assert gateway_key not in repr(gateway.glossary.calls)


async def test_one_agent_acting_for_two_people_calls_with_each_persons_credential() -> (
    None
):
    gateway = MadeUpGateway()
    headers, raw_body = mcp_request("tools/call", name="notes__get_note")

    await handle_mcp_request(gateway.parts, KEY_OF_AGENT_FOR_ALICE, headers, raw_body)
    await handle_mcp_request(gateway.parts, KEY_OF_AGENT_FOR_BOB, headers, raw_body)

    assert [call.credential for call in gateway.notes.calls] == [
        "notes-token-of-alice",
        "notes-token-of-bob",
    ]
    assert [record.person for record in gateway.recorder.records] == [
        "alice",
        "alice",
        "bob",
        "bob",
    ]


@pytest.mark.parametrize(
    ("gateway_key", "name", "server_name", "tool_name"),
    [
        # Outside the tools the grant names.
        (KEY_OF_AGENT_FOR_ALICE, "notes__delete_note", "notes", "delete_note"),
        # No grant on the server.
        (KEY_OF_AGENT_FOR_NOBODY, "notes__search_notes", "notes", "search_notes"),
    ],
)
async def test_a_call_with_no_grant_reaches_no_server_and_is_answered_as_unknown(
    gateway_key: str, name: str, server_name: str, tool_name: str
) -> None:
    gateway = MadeUpGateway()

    with pytest.raises(UnknownToolError) as refused:
        await handle_mcp_request(
            gateway.parts, gateway_key, *mcp_request("tools/call", name=name)
        )
    with pytest.raises(UnknownToolError) as unknown:
        await handle_mcp_request(
            gateway.parts,
            gateway_key,
            *mcp_request("tools/call", name="notes_search_notes"),
        )

    assert answer_of(refused.value) == answer_of(unknown.value)
    assert (refused.value.status, refused.value.code) == (400, -32602)
    assert (refused.value.request_id, unknown.value.request_id) == (7, 7)
    assert (gateway.notes.calls, gateway.glossary.calls) == ([], [])
    of_refused, of_unknown = gateway.recorder.records
    assert (of_refused.outcome, of_refused.server_name, of_refused.tool_name) == (
        "refused",
        server_name,
        tool_name,
    )
    assert (of_unknown.outcome, of_unknown.server_name, of_unknown.tool_name) == (
        "unknown_tool",
        "",
        "",
    )


@pytest.mark.parametrize("name", ["notes__search_notes", "glossary__look_up_term"])
async def test_every_call_of_a_caller_with_no_grants_is_refused(name: str) -> None:
    gateway = MadeUpGateway(access=MadeUpAccessPolicy(grants={}))

    with pytest.raises(UnknownToolError):
        await handle_mcp_request(
            gateway.parts,
            KEY_OF_AGENT_FOR_ALICE,
            *mcp_request("tools/call", name=name),
        )

    assert (gateway.notes.calls, gateway.glossary.calls) == ([], [])
    assert [record.outcome for record in gateway.recorder.records] == ["refused"]


@pytest.mark.parametrize("name", ["search_notes", "no-such-server__search_notes"])
async def test_a_name_with_no_server_of_the_gateway_is_an_unknown_tool(name: str) -> None:
    gateway = MadeUpGateway()

    with pytest.raises(UnknownToolError):
        await handle_mcp_request(
            gateway.parts,
            KEY_OF_AGENT_FOR_ALICE,
            *mcp_request("tools/call", name=name),
        )

    assert gateway.access.asked_about == []
    assert (gateway.notes.calls, gateway.glossary.calls) == ([], [])
    assert [record.outcome for record in gateway.recorder.records] == ["unknown_tool"]


@pytest.mark.parametrize(
    "name", ["notes__search_notes", "notes__delete_note", "no-such-server__tool"]
)
async def test_no_record_holds_arguments_or_a_result(name: str) -> None:
    gateway = MadeUpGateway(notes=MadeUpToolServer(result=result_with_text()))
    request = mcp_request("tools/call", name=name, arguments={"query": PRIVATE_ARGUMENT})

    try:
        await handle_mcp_request(gateway.parts, KEY_OF_AGENT_FOR_ALICE, *request)
    except UnknownToolError:
        pass

    assert gateway.recorder.records
    assert PRIVATE_ARGUMENT not in repr(gateway.recorder.records)
    assert PRIVATE_RESULT not in repr(gateway.recorder.records)


@dataclass
class RecorderThatCannotWriteAllowed(RecordingCallRecorder):
    async def record(self, call: CallRecord) -> None:
        if call.outcome == "allowed":
            raise RuntimeError(TEXT_OF_A_RECORDER_ERROR)
        self.records.append(call)


async def test_when_the_allowed_record_cannot_be_written_the_server_is_not_reached(
    caplog: pytest.LogCaptureFixture,
) -> None:
    gateway = MadeUpGateway(recorder=RecorderThatCannotWriteAllowed())

    with pytest.raises(CallNotRecordedError) as refused:
        await handle_mcp_request(
            gateway.parts,
            KEY_OF_AGENT_FOR_ALICE,
            *mcp_request("tools/call", name="notes__get_note"),
        )

    assert (refused.value.status, refused.value.request_id) == (503, 7)
    assert gateway.notes.calls == []
    # The log line names the failure and the error's class, and not the error's text.
    assert "could not be written" in caplog.text
    assert "RuntimeError" in caplog.text
    assert TEXT_OF_A_RECORDER_ERROR not in caplog.text
    [record] = gateway.recorder.records
    assert (record.outcome, record.server_name, record.tool_name) == (
        "not_recorded",
        "notes",
        "get_note",
    )


async def test_when_no_record_can_be_written_a_call_still_gets_503_and_is_not_sent() -> (
    None
):
    gateway = MadeUpGateway(recorder=RecordingCallRecorder(fails=True))

    with pytest.raises(CallNotRecordedError):
        await handle_mcp_request(
            gateway.parts,
            KEY_OF_AGENT_FOR_ALICE,
            *mcp_request("tools/call", name="notes__get_note"),
        )

    assert gateway.notes.calls == []


@pytest.mark.parametrize(
    ("result", "outcome"),
    [
        (result_with_text(isError=True), "tool_error"),
        (
            result_with_text(resultType="input_required", requestState="state-1"),
            "input_required",
        ),
    ],
)
async def test_a_tools_own_failure_and_a_request_for_input_are_returned_as_they_came(
    result: ToolCallResult, outcome: Outcome
) -> None:
    gateway = MadeUpGateway(notes=MadeUpToolServer(result=result))

    response = await handle_mcp_request(
        gateway.parts,
        KEY_OF_AGENT_FOR_ALICE,
        *mcp_request("tools/call", name="notes__get_note"),
    )

    assert response["result"] == result.body
    assert [record.outcome for record in gateway.recorder.records] == ["allowed", outcome]


async def test_a_call_sent_again_with_the_answers_passes_every_check_again() -> None:
    asks = result_with_text(resultType="input_required", requestState="state-1")
    gateway = MadeUpGateway(notes=MadeUpToolServer(result=asks))
    answers = {"confirm": {"action": "accept"}}

    await handle_mcp_request(
        gateway.parts,
        KEY_OF_AGENT_FOR_ALICE,
        *mcp_request("tools/call", request_id=1, name="notes__get_note"),
    )
    await handle_mcp_request(
        gateway.parts,
        KEY_OF_AGENT_FOR_ALICE,
        *mcp_request(
            "tools/call",
            request_id=2,
            name="notes__get_note",
            inputResponses=answers,
            requestState="state-1",
        ),
    )

    assert len(gateway.access.asked_about) == 2
    assert gateway.rate_limiter.asked_for == [AGENT_FOR_ALICE, AGENT_FOR_ALICE]
    assert [record.outcome for record in gateway.recorder.records] == [
        "allowed",
        "input_required",
        "allowed",
        "input_required",
    ]
    _, second_call = gateway.notes.calls
    assert second_call.params == {
        "name": "get_note",
        "inputResponses": answers,
        "requestState": "state-1",
        "_meta": META,
    }


@pytest.mark.parametrize(
    ("failure", "outcome"),
    [
        (ServerFailedError("The server failed."), "server_failed"),
        (ServerTimeoutError("The server did not answer in time."), "server_timeout"),
        (RuntimeError("a fault in the server client"), "gateway_failed"),
    ],
)
async def test_a_call_to_a_server_that_fails_is_sent_once_and_recorded_as_it_ended(
    failure: Exception, outcome: Outcome
) -> None:
    gateway = MadeUpGateway(notes=MadeUpToolServer(fails_with=failure))

    with pytest.raises(type(failure)) as failed:
        await handle_mcp_request(
            gateway.parts,
            KEY_OF_AGENT_FOR_ALICE,
            *mcp_request("tools/call", name="notes__get_note"),
        )

    assert failed.value is failure
    assert len(gateway.notes.calls) == 1
    allowed, last = gateway.recorder.records
    assert (allowed.outcome, last.outcome) == ("allowed", outcome)
    assert allowed.request_id == last.request_id
