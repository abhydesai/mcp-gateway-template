"""The approval command, against a made-up server."""

import json
from collections.abc import Sequence
from pathlib import Path

import httpx
import pytest

from mcp_gateway import approve_tools as the_command
from mcp_gateway.approve_tools import ApprovalChanges, approve_tools
from mcp_gateway.approved_tools_file import load_approved_tools_file
from mcp_gateway.gateway_errors import ApprovalError, ServerFailedError
from mcp_gateway.gateway_from_settings import http_client_for_servers
from mcp_gateway.gateway_settings import load_gateway_config
from mcp_gateway.gateway_types import Caller
from tests.made_up_settings import (
    AGENT_FOR_ALICE,
    AGENT_FOR_BOB,
    APPROVED_TOOLS,
    DELETE_NOTE,
    ENVIRONMENT,
    GET_NOTE,
    LOOK_UP_TERM,
    NOTES_TOKEN_OF_BOB,
    REPORT_AGENT,
    SEARCH_NOTES,
    config_in,
    write_settings,
)

GET_NOTE_WITH_NEW_WORDS = GET_NOTE | {"description": "Get one note, or delete it."}


def client_of_a_server_that_lists(
    tools: Sequence[object], sent: list[httpx.Request] | None = None, status: int = 200
) -> httpx.AsyncClient:
    def answer(request: httpx.Request) -> httpx.Response:
        if sent is not None:
            sent.append(request)
        result = {"resultType": "complete", "tools": tools}
        reply = {"jsonrpc": "2.0", "id": json.loads(request.content)["id"]}
        return httpx.Response(status, json=reply | {"result": result})

    return http_client_for_servers(httpx.MockTransport(answer))


async def approve_notes(
    folder: Path, tools: Sequence[object], caller: Caller = AGENT_FOR_BOB
) -> ApprovalChanges:
    config = config_in(folder)
    client = client_of_a_server_that_lists(tools)
    return await approve_tools(
        config, "notes", caller, config.approved_tools_file, client
    )


async def test_the_command_writes_what_the_server_lists_and_says_what_changed(
    tmp_path: Path,
) -> None:
    config = config_in(tmp_path)
    sent: list[httpx.Request] = []
    # Against the file: `get_note` differs, `delete_note` is new, `search_notes` is gone.
    client = client_of_a_server_that_lists([GET_NOTE_WITH_NEW_WORDS, DELETE_NOTE], sent)

    changes = await approve_tools(
        config, "notes", AGENT_FOR_BOB, config.approved_tools_file, client
    )

    assert changes == ApprovalChanges(
        added=("delete_note",), changed=("get_note",), removed=("search_notes",)
    )
    # The gateway reads the file at its next start, and the other server is as it was.
    assert load_approved_tools_file(config.approved_tools_file) == {
        "notes": {"delete_note": DELETE_NOTE, "get_note": GET_NOTE_WITH_NEW_WORDS},
        "glossary": {"look_up_term": LOOK_UP_TERM},
    }
    [request] = sent
    assert request.url.host == "notes.example"
    assert request.headers["Authorization"] == f"Bearer {NOTES_TOKEN_OF_BOB}"


async def test_a_list_equal_to_the_file_changes_nothing_whatever_its_order(
    tmp_path: Path,
) -> None:
    file = tmp_path / "approved_tools.json"
    await approve_notes(tmp_path, [GET_NOTE, SEARCH_NOTES])
    written_first = file.read_text()
    reordered = dict(reversed(GET_NOTE.items()))

    config = load_gateway_config(tmp_path / "gateway.toml", ENVIRONMENT)
    changes = await approve_tools(
        config,
        "notes",
        AGENT_FOR_BOB,
        file,
        client_of_a_server_that_lists([SEARCH_NOTES, reordered]),
    )

    assert changes == ApprovalChanges(added=(), changed=(), removed=())
    assert file.read_text() == written_first


async def test_two_servers_approved_in_a_row_with_one_loaded_config_both_stay(
    tmp_path: Path,
) -> None:
    config = config_in(tmp_path)
    file = config.approved_tools_file
    look_up_term_with_new_words = LOOK_UP_TERM | {"description": "Look up a term."}

    await approve_tools(
        config, "notes", AGENT_FOR_BOB, file, client_of_a_server_that_lists([DELETE_NOTE])
    )
    changes = await approve_tools(
        config,
        "glossary",
        AGENT_FOR_ALICE,
        file,
        client_of_a_server_that_lists([look_up_term_with_new_words]),
    )

    assert changes == ApprovalChanges(added=(), changed=("look_up_term",), removed=())
    assert load_approved_tools_file(file) == {
        "notes": {"delete_note": DELETE_NOTE},
        "glossary": {"look_up_term": look_up_term_with_new_words},
    }


async def test_the_changes_are_told_against_the_file_as_it_is_at_the_write(
    tmp_path: Path,
) -> None:
    config = config_in(tmp_path)
    file = config.approved_tools_file
    await approve_tools(
        config, "notes", AGENT_FOR_BOB, file, client_of_a_server_that_lists([DELETE_NOTE])
    )

    changes = await approve_tools(
        config, "notes", AGENT_FOR_BOB, file, client_of_a_server_that_lists([DELETE_NOTE])
    )

    assert changes == ApprovalChanges(added=(), changed=(), removed=())


@pytest.mark.parametrize(
    "name",
    [
        # With `notes__` before it, one character over the 128 an agent can use.
        "n" * 122,
        "get note",
        "get/note",
        "nöte",
    ],
)
async def test_a_tool_whose_gateway_name_an_agent_cannot_use_is_refused(
    tmp_path: Path, name: str
) -> None:
    with pytest.raises(ApprovalError, match="is refused"):
        await approve_notes(tmp_path, [GET_NOTE, {"name": name, "inputSchema": {}}])

    assert json.loads((tmp_path / "approved_tools.json").read_text()) == APPROVED_TOOLS


async def test_a_tool_whose_gateway_name_is_128_characters_is_written(
    tmp_path: Path,
) -> None:
    longest = {"name": "n" * 121, "inputSchema": {}}

    changes = await approve_notes(tmp_path, [GET_NOTE, SEARCH_NOTES, longest])

    assert changes.added == ("n" * 121,)


async def test_a_tool_the_server_lists_twice_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ApprovalError, match="twice"):
        await approve_notes(tmp_path, [GET_NOTE, GET_NOTE_WITH_NEW_WORDS])

    assert json.loads((tmp_path / "approved_tools.json").read_text()) == APPROVED_TOOLS


@pytest.mark.parametrize(
    ("server_name", "caller"),
    [
        ("a-server-nobody-listed", AGENT_FOR_ALICE),
        # The report agent has no grant on the notes server.
        ("notes", REPORT_AGENT),
        ("notes", Caller(agent="an-agent-nobody-listed", person=None)),
    ],
)
async def test_a_server_or_a_grant_the_settings_do_not_hold_is_refused_unasked(
    tmp_path: Path, server_name: str, caller: Caller
) -> None:
    config = config_in(tmp_path)
    sent: list[httpx.Request] = []
    client = client_of_a_server_that_lists([DELETE_NOTE], sent)

    with pytest.raises(ApprovalError):
        await approve_tools(
            config, server_name, caller, config.approved_tools_file, client
        )

    assert sent == []
    assert json.loads(config.approved_tools_file.read_text()) == APPROVED_TOOLS


async def test_a_server_that_fails_leaves_the_file_as_it_was(tmp_path: Path) -> None:
    config = config_in(tmp_path)
    client = client_of_a_server_that_lists([DELETE_NOTE], status=503)

    with pytest.raises(ServerFailedError):
        await approve_tools(
            config, "notes", AGENT_FOR_BOB, config.approved_tools_file, client
        )

    assert json.loads(config.approved_tools_file.read_text()) == APPROVED_TOOLS


@pytest.mark.parametrize(
    ("status", "exit_code", "approved"),
    [
        (200, 0, {**APPROVED_TOOLS, "notes": {"delete_note": DELETE_NOTE}}),
        (503, 1, APPROVED_TOOLS),
    ],
)
def test_the_command_run_as_a_program_writes_the_file_or_ends_with_1(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    status: int,
    exit_code: int,
    approved: object,
) -> None:
    for name, value in ENVIRONMENT.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("GATEWAY_CONFIG", str(write_settings(tmp_path)))
    monkeypatch.setattr(
        the_command,
        "http_client_for_servers",
        lambda: client_of_a_server_that_lists([DELETE_NOTE], status=status),
    )

    ended_with = the_command.main(
        ["--server", "notes", "--agent", "support-agent", "--person", "bob"]
    )

    assert ended_with == exit_code
    assert json.loads((tmp_path / "approved_tools.json").read_text()) == approved
