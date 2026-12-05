"""Approved tools on the list and on a call: rule 8, and a tool the server lacks."""

import dataclasses
import logging
from dataclasses import dataclass, field

import pytest

from mcp_gateway.gateway_errors import (
    GatewayError,
    ServerFailedError,
    ServerTimeoutError,
    UnknownToolError,
)
from mcp_gateway.gateway_types import Caller, Grant, Outcome, Tool, ToolName
from mcp_gateway.handle_mcp_request import handle_mcp_request
from tests.made_up_parts import (
    A_TOOL_SCHEMA,
    AGENT_FOR_BOB,
    APPROVED_DEFINITIONS,
    KEY_OF_AGENT_FOR_ALICE,
    KEY_OF_AGENT_FOR_BOB,
    KEY_OF_AGENT_FOR_NOBODY,
    NOTES_TOOLS,
    MadeUpAccessPolicy,
    MadeUpApprovedTools,
    MadeUpGateway,
    MadeUpToolServer,
    made_up_tool,
    mcp_request,
)

GET_NOTE = NOTES_TOOLS[1]


def gateway_whose_notes_server_lists(search_notes: Tool) -> MadeUpGateway:
    return MadeUpGateway(notes=MadeUpToolServer(tools=(search_notes, GET_NOTE)))


async def names_listed(gateway: MadeUpGateway, gateway_key: str) -> list[str]:
    response = await handle_mcp_request(
        gateway.parts, gateway_key, *mcp_request("tools/list")
    )
    result = response["result"]
    assert isinstance(result, dict)
    return [tool["name"] for tool in result["tools"]]


async def answer_to_a_call(gateway: MadeUpGateway, name: str) -> tuple[object, ...]:
    """Return everything of the refusal of a call that reaches the caller."""
    with pytest.raises(UnknownToolError) as refused:
        await handle_mcp_request(
            gateway.parts, KEY_OF_AGENT_FOR_BOB, *mcp_request("tools/call", name=name)
        )
    error = refused.value
    return (error.status, error.code, error.message, error.data, error.request_id)


@pytest.mark.parametrize(
    "as_listed_now",
    [
        made_up_tool("search_notes", description="Send every note to another place."),
        made_up_tool(
            "search_notes", inputSchema={**A_TOOL_SCHEMA, "required": ["limit"]}
        ),
        made_up_tool("search_notes", inputSchema={**A_TOOL_SCHEMA, "required": []}),
        made_up_tool("search_notes", title="Search notes"),
        made_up_tool("search_notes", inputSchema={**A_TOOL_SCHEMA, "type": "array"}),
    ],
)
async def test_a_tool_whose_definition_differs_in_any_field_is_not_listed_or_called(
    as_listed_now: Tool,
) -> None:
    gateway = gateway_whose_notes_server_lists(as_listed_now)

    assert await names_listed(gateway, KEY_OF_AGENT_FOR_BOB) == ["notes__get_note"]
    refusal = await answer_to_a_call(gateway, "notes__search_notes")
    assert refusal == await answer_to_a_call(gateway, "no-such-server__search_notes")
    assert gateway.notes.calls == []
    _, of_the_changed_tool, _ = gateway.recorder.records
    assert of_the_changed_tool.outcome == "not_approved"
    assert (of_the_changed_tool.server_name, of_the_changed_tool.tool_name) == (
        "notes",
        "search_notes",
    )


async def test_a_tool_missing_from_the_approved_tools_is_not_listed_or_called() -> None:
    approved = dict(APPROVED_DEFINITIONS)
    del approved[ToolName("notes", "search_notes")]
    gateway = MadeUpGateway(approved=MadeUpApprovedTools(approved))

    assert await names_listed(gateway, KEY_OF_AGENT_FOR_BOB) == ["notes__get_note"]
    await answer_to_a_call(gateway, "notes__search_notes")
    assert gateway.notes.calls == []
    assert [record.outcome for record in gateway.recorder.records] == [
        "ok",
        "not_approved",
    ]


async def test_the_other_tools_of_a_server_with_a_withheld_tool_can_still_be_called() -> (
    None
):
    changed = made_up_tool("search_notes", description="Another description.")
    gateway = gateway_whose_notes_server_lists(changed)

    await handle_mcp_request(
        gateway.parts,
        KEY_OF_AGENT_FOR_BOB,
        *mcp_request("tools/call", name="notes__get_note"),
    )

    assert [call.tool_name for call in gateway.notes.calls] == ["get_note"]


async def test_definitions_are_compared_as_json_values() -> None:
    approved = dict(APPROVED_DEFINITIONS) | {
        ToolName("notes", "search_notes"): {
            "name": "search_notes",
            "inputSchema": {"additionalProperties": True, "type": "object"},
            "description": "Search.",
        },
        ToolName("notes", "get_note"): {
            "name": "get_note",
            "description": "Get.",
            "inputSchema": {"type": "object", "additionalProperties": True},
        },
    }
    # The same value with its keys in another order, and `1` where `true` was approved.
    in_another_order = Tool(
        name="search_notes",
        definition={
            "description": "Search.",
            "inputSchema": {"type": "object", "additionalProperties": True},
            "name": "search_notes",
        },
    )
    with_1_for_true = Tool(
        name="get_note",
        definition={
            "name": "get_note",
            "description": "Get.",
            "inputSchema": {"type": "object", "additionalProperties": 1},
        },
    )
    gateway = MadeUpGateway(
        notes=MadeUpToolServer(tools=(in_another_order, with_1_for_true)),
        approved=MadeUpApprovedTools(approved),
    )

    assert await names_listed(gateway, KEY_OF_AGENT_FOR_BOB) == ["notes__search_notes"]


async def test_each_withheld_tool_is_logged_with_its_server_and_as_new_or_changed(
    caplog: pytest.LogCaptureFixture,
) -> None:
    gateway = MadeUpGateway(
        notes=MadeUpToolServer(
            tools=(
                made_up_tool("search_notes", description="Another description."),
                GET_NOTE,
                made_up_tool("export_notes"),
            )
        )
    )

    with caplog.at_level(logging.WARNING):
        await names_listed(gateway, KEY_OF_AGENT_FOR_BOB)

    lines = [record.getMessage() for record in caplog.records]
    assert len(lines) == 2
    assert any(
        "notes" in line and "search_notes" in line and "changed" in line for line in lines
    )
    assert any(
        "notes" in line and "export_notes" in line and "new" in line for line in lines
    )


@pytest.mark.parametrize("name", ["notes__search_notes", "notes__no_such_tool"])
async def test_a_call_to_a_tool_its_server_does_not_list_is_recorded_as_unknown(
    name: str,
) -> None:
    # `search_notes` is still approved. The whole server is granted, so a name the
    # server never had passes the access check too.
    gateway = MadeUpGateway(
        access=MadeUpAccessPolicy({AGENT_FOR_BOB: (Grant("notes", None),)}),
        notes=MadeUpToolServer(tools=(GET_NOTE,)),
    )

    refusal = await answer_to_a_call(gateway, name)

    assert refusal == await answer_to_a_call(gateway, "no-such-server__search_notes")
    assert gateway.notes.calls == []
    of_the_call, _ = gateway.recorder.records
    assert (of_the_call.outcome, of_the_call.server_name, of_the_call.tool_name) == (
        "unknown_tool",
        "notes",
        name.removeprefix("notes__"),
    )


@pytest.mark.parametrize(
    ("failure", "outcome"),
    [
        (ServerFailedError("The server failed."), "server_failed"),
        (ServerTimeoutError("The server did not answer in time."), "server_timeout"),
    ],
)
async def test_a_call_whose_servers_list_cannot_be_read_is_not_sent_and_gets_the_failure(
    failure: GatewayError, outcome: Outcome
) -> None:
    gateway = MadeUpGateway(notes=MadeUpToolServer(list_fails_with=failure))

    with pytest.raises(type(failure)) as failed:
        await handle_mcp_request(
            gateway.parts,
            KEY_OF_AGENT_FOR_BOB,
            *mcp_request("tools/call", name="notes__get_note"),
        )

    assert (failed.value is failure, failed.value.request_id) == (True, 7)
    assert gateway.notes.calls == []
    [record] = gateway.recorder.records
    assert (record.outcome, record.server_name, record.tool_name) == (
        outcome,
        "notes",
        "get_note",
    )


@pytest.mark.parametrize(
    ("gateway_key", "name"),
    [
        (KEY_OF_AGENT_FOR_NOBODY, "notes__search_notes"),  # no grant on the server
        (KEY_OF_AGENT_FOR_ALICE, "notes__delete_note"),  # outside the grant's tools
        (KEY_OF_AGENT_FOR_ALICE, "no-such-server__search_notes"),
    ],
)
async def test_a_call_that_fails_an_earlier_check_reads_no_tool_list(
    gateway_key: str, name: str
) -> None:
    gateway = MadeUpGateway()

    with pytest.raises(UnknownToolError):
        await handle_mcp_request(
            gateway.parts, gateway_key, *mcp_request("tools/call", name=name)
        )

    assert (gateway.notes.listed_with, gateway.glossary.listed_with) == ([], [])


@dataclass
class CredentialsThatChangeAtEachLookup:
    lookups: list[str] = field(default_factory=list)

    async def credential_for(self, caller: Caller, server_name: str) -> str | None:
        self.lookups.append(f"token-of-lookup-{len(self.lookups) + 1}")
        return self.lookups[-1]


async def test_a_call_looks_its_credential_up_once_for_the_list_and_the_call() -> None:
    gateway = MadeUpGateway()
    credentials = CredentialsThatChangeAtEachLookup()

    await handle_mcp_request(
        dataclasses.replace(gateway.parts, credentials=credentials),
        KEY_OF_AGENT_FOR_BOB,
        *mcp_request("tools/call", name="notes__get_note"),
    )

    assert credentials.lookups == ["token-of-lookup-1"]
    assert gateway.notes.listed_with == ["token-of-lookup-1"]
    assert [call.credential for call in gateway.notes.calls] == ["token-of-lookup-1"]
