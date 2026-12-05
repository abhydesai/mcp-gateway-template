"""`tools/list` with made-up parts: rules 4 (list), 5, 6, 18 and 19."""

import asyncio
import logging
from collections.abc import Mapping
from dataclasses import dataclass, field

import pytest

from mcp_gateway.gateway_errors import (
    RateLimitedError,
    ServerFailedError,
    ServerTimeoutError,
)
from mcp_gateway.gateway_types import ToolList, ToolName
from mcp_gateway.handle_mcp_request import handle_mcp_request
from tests.made_up_parts import (
    APPROVED_DEFINITIONS,
    GLOSSARY_TOOLS,
    KEY_OF_AGENT_FOR_ALICE,
    KEY_OF_AGENT_FOR_BOB,
    KEY_OF_AGENT_FOR_NOBODY,
    NOTES_TOOLS,
    MadeUpAccessPolicy,
    MadeUpApprovedTools,
    MadeUpGateway,
    MadeUpToolServer,
    RecordingCallRecorder,
    RecordingRateLimiter,
    SettableClock,
    mcp_request,
)


async def result_of_a_list(gateway: MadeUpGateway, gateway_key: str) -> Mapping:
    response = await handle_mcp_request(
        gateway.parts, gateway_key, *mcp_request("tools/list")
    )
    result = response["result"]
    assert isinstance(result, Mapping)
    return result


async def names_listed(gateway: MadeUpGateway, gateway_key: str) -> list[str]:
    result = await result_of_a_list(gateway, gateway_key)
    return [tool["name"] for tool in result["tools"]]


async def test_the_list_is_one_private_page_of_granted_tools_as_servers_gave_them() -> (
    None
):
    gateway = MadeUpGateway()
    search_notes, get_note, _ = NOTES_TOOLS

    result = await result_of_a_list(gateway, KEY_OF_AGENT_FOR_ALICE)

    # By server name, then in the server's order. `delete_note` is outside the grant.
    assert result == {
        "resultType": "complete",
        "tools": [
            {**GLOSSARY_TOOLS[0].definition, "name": "glossary__look_up_term"},
            {**search_notes.definition, "name": "notes__search_notes"},
            {**get_note.definition, "name": "notes__get_note"},
        ],
        "ttlMs": 0,
        "cacheScope": "private",
    }


async def test_callers_with_different_grants_get_different_lists_from_the_servers() -> (
    None
):
    gateway = MadeUpGateway()

    assert await names_listed(gateway, KEY_OF_AGENT_FOR_BOB) == [
        "notes__search_notes",
        "notes__get_note",
    ]
    assert await names_listed(gateway, KEY_OF_AGENT_FOR_NOBODY) == [
        "glossary__look_up_term"
    ]
    assert len(await names_listed(gateway, KEY_OF_AGENT_FOR_ALICE)) == 3


async def test_a_caller_with_no_grants_gets_an_empty_list_and_no_server_is_read() -> None:
    gateway = MadeUpGateway(access=MadeUpAccessPolicy(grants={}))

    assert await names_listed(gateway, KEY_OF_AGENT_FOR_ALICE) == []
    assert (gateway.notes.listed_with, gateway.glossary.listed_with) == ([], [])


async def test_each_server_is_read_with_the_credential_of_the_callers_grant_on_it() -> (
    None
):
    gateway = MadeUpGateway()

    await names_listed(gateway, KEY_OF_AGENT_FOR_ALICE)
    await names_listed(gateway, KEY_OF_AGENT_FOR_NOBODY)

    assert gateway.notes.listed_with == ["notes-token-of-alice"]
    assert gateway.glossary.listed_with == [
        "glossary-token-of-alice",
        "glossary-token-of-report-agent",
    ]


TEXT_OF_AN_ERROR = "a-reply-or-a-credential-the-error-carried"


@pytest.mark.parametrize(
    "failure",
    [
        ServerFailedError(TEXT_OF_AN_ERROR),
        ServerTimeoutError("The server did not answer in time."),
        RuntimeError(TEXT_OF_AN_ERROR),
    ],
)
async def test_when_one_server_fails_the_other_servers_tools_are_still_listed(
    failure: Exception, caplog: pytest.LogCaptureFixture
) -> None:
    gateway = MadeUpGateway(glossary=MadeUpToolServer(list_fails_with=failure))

    with caplog.at_level(logging.ERROR):
        names = await names_listed(gateway, KEY_OF_AGENT_FOR_ALICE)

    assert names == ["notes__search_notes", "notes__get_note"]
    assert any("glossary" in record.getMessage() for record in caplog.records)
    # The log line names the error's kind and leaves its text out.
    assert type(failure).__name__ in caplog.text
    assert TEXT_OF_AN_ERROR not in caplog.text
    assert [record.outcome for record in gateway.recorder.records] == ["ok"]


@dataclass
class ToolServerThatNotesWhenItIsRead(MadeUpToolServer):
    name: str = ""
    seen: list[str] = field(default_factory=list)

    async def list_tools(self, credential: str | None) -> ToolList:
        self.seen.append(f"{self.name} asked")
        await asyncio.sleep(0)
        self.seen.append(f"{self.name} answered")
        return await super().list_tools(credential)


async def test_the_servers_of_a_caller_are_read_at_the_same_time() -> None:
    seen: list[str] = []
    gateway = MadeUpGateway(
        notes=ToolServerThatNotesWhenItIsRead(name="notes", seen=seen),
        glossary=ToolServerThatNotesWhenItIsRead(name="glossary", seen=seen),
    )

    await names_listed(gateway, KEY_OF_AGENT_FOR_ALICE)

    assert sorted(seen[:2]) == ["glossary asked", "notes asked"]


async def test_within_its_lifetime_a_servers_list_is_fetched_once_and_then_again() -> (
    None
):
    gateway = MadeUpGateway(notes=MadeUpToolServer(seconds_to_live=30.0))

    for seconds_later in (0.0, 29.0, 31.0, 59.0):
        gateway.clock.time = 1000.0 + seconds_later
        assert len(await names_listed(gateway, KEY_OF_AGENT_FOR_BOB)) == 2

    assert len(gateway.notes.listed_with) == 2


async def test_a_list_is_kept_for_60_seconds_at_most_whatever_the_server_gives() -> None:
    gateway = MadeUpGateway(notes=MadeUpToolServer(seconds_to_live=3600.0))

    for seconds_later in (0.0, 59.0, 61.0):
        gateway.clock.time = 1000.0 + seconds_later
        await names_listed(gateway, KEY_OF_AGENT_FOR_BOB)

    assert len(gateway.notes.listed_with) == 2


@dataclass
class ApprovedToolsThatTakeTenSecondsALookup(MadeUpApprovedTools):
    clock: SettableClock = field(default_factory=SettableClock)

    async def approved_definition(self, tool: ToolName) -> Mapping[str, object] | None:
        self.clock.time += 10.0
        return await super().approved_definition(tool)


async def test_a_lists_lifetime_starts_when_the_server_returns_the_list() -> None:
    clock = SettableClock()
    gateway = MadeUpGateway(
        notes=MadeUpToolServer(seconds_to_live=30.0),
        approved=ApprovedToolsThatTakeTenSecondsALookup(APPROVED_DEFINITIONS, clock),
        clock=clock,
    )

    await names_listed(gateway, KEY_OF_AGENT_FOR_BOB)
    clock.time = 1000.0 + 31.0
    await names_listed(gateway, KEY_OF_AGENT_FOR_BOB)

    assert len(gateway.notes.listed_with) == 2


async def test_a_list_made_for_one_caller_is_not_served_to_another_caller() -> None:
    gateway = MadeUpGateway(notes=MadeUpToolServer(seconds_to_live=30.0))

    for gateway_key in (KEY_OF_AGENT_FOR_ALICE, KEY_OF_AGENT_FOR_BOB) * 2:
        await names_listed(gateway, gateway_key)

    assert gateway.notes.listed_with == ["notes-token-of-alice", "notes-token-of-bob"]


async def test_a_list_that_is_the_same_for_every_caller_is_kept_once_for_the_server() -> (
    None
):
    glossary = MadeUpToolServer(seconds_to_live=30.0, same_for_every_caller=True)
    gateway = MadeUpGateway(glossary=glossary)

    await names_listed(gateway, KEY_OF_AGENT_FOR_ALICE)
    names = await names_listed(gateway, KEY_OF_AGENT_FOR_NOBODY)

    assert names == ["glossary__look_up_term"]
    assert glossary.listed_with == ["glossary-token-of-alice"]


async def test_a_fetch_that_failed_is_not_kept() -> None:
    notes = MadeUpToolServer(
        seconds_to_live=30.0, list_fails_with=ServerFailedError("The server failed.")
    )
    gateway = MadeUpGateway(notes=notes)

    assert await names_listed(gateway, KEY_OF_AGENT_FOR_BOB) == []
    notes.list_fails_with = None

    assert len(await names_listed(gateway, KEY_OF_AGENT_FOR_BOB)) == 2
    assert len(notes.listed_with) == 2


async def test_a_call_is_checked_against_the_list_kept_for_its_caller() -> None:
    gateway = MadeUpGateway(notes=MadeUpToolServer(seconds_to_live=30.0))

    await names_listed(gateway, KEY_OF_AGENT_FOR_BOB)
    await handle_mcp_request(
        gateway.parts,
        KEY_OF_AGENT_FOR_BOB,
        *mcp_request("tools/call", name="notes__get_note"),
    )

    assert len(gateway.notes.listed_with) == 1
    assert len(gateway.notes.calls) == 1


async def test_a_rate_limited_list_reads_no_server() -> None:
    gateway = MadeUpGateway(rate_limiter=RecordingRateLimiter(allows=False))

    with pytest.raises(RateLimitedError):
        await handle_mcp_request(
            gateway.parts, KEY_OF_AGENT_FOR_ALICE, *mcp_request("tools/list")
        )

    assert (gateway.notes.listed_with, gateway.glossary.listed_with) == ([], [])
    [record] = gateway.recorder.records
    assert (record.outcome, record.method) == ("rate_limited", "tools/list")


async def test_when_the_record_of_a_list_cannot_be_written_the_list_is_returned() -> None:
    gateway = MadeUpGateway(recorder=RecordingCallRecorder(fails=True))

    assert len(await names_listed(gateway, KEY_OF_AGENT_FOR_ALICE)) == 3


@dataclass
class ToolServerWhoseListDoesNotCome(MadeUpToolServer):
    reached: asyncio.Event = field(default_factory=asyncio.Event)

    async def list_tools(self, credential: str | None) -> ToolList:
        self.reached.set()
        await asyncio.Event().wait()
        return await super().list_tools(credential)


async def test_a_list_cancelled_while_a_server_is_read_is_recorded_as_cancelled() -> None:
    notes = ToolServerWhoseListDoesNotCome()
    gateway = MadeUpGateway(notes=notes)
    listing = asyncio.create_task(
        handle_mcp_request(
            gateway.parts, KEY_OF_AGENT_FOR_ALICE, *mcp_request("tools/list")
        )
    )
    await notes.reached.wait()

    listing.cancel()
    with pytest.raises(asyncio.CancelledError):
        await listing

    [record] = gateway.recorder.records
    assert (record.outcome, record.method) == ("cancelled", "tools/list")
