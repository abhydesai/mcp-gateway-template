"""The callers, grants, credentials and approved tools built from the settings."""

import hmac
from pathlib import Path

import pytest

from mcp_gateway import parts_from_settings
from mcp_gateway.gateway_types import Caller, Grant, ToolName
from mcp_gateway.parts_from_settings import (
    FileApprovedTools,
    SettingsAccessPolicy,
    SettingsCallerDirectory,
    SettingsServerCredentials,
)
from tests.made_up_settings import (
    AGENT_FOR_ALICE,
    AGENT_FOR_BOB,
    GET_NOTE,
    KEY_OF_ALICE,
    KEY_OF_BOB,
    KEY_OF_THE_REPORT_AGENT,
    NOTES_TOKEN_OF_ALICE,
    NOTES_TOKEN_OF_BOB,
    REPORT_AGENT,
    config_in,
)

A_STRANGER = Caller(agent="an-agent-the-settings-do-not-name", person=None)


@pytest.mark.parametrize(
    ("key", "caller"),
    [
        (KEY_OF_ALICE, AGENT_FOR_ALICE),
        (KEY_OF_BOB, AGENT_FOR_BOB),
        (KEY_OF_THE_REPORT_AGENT, REPORT_AGENT),
        ("a-key-nobody-has", None),
        (KEY_OF_ALICE[:-1], None),
        (KEY_OF_ALICE + "x", None),
        (KEY_OF_ALICE.upper(), None),
        ("", None),
        ("a-key-that-is-not-plain-ascii-é", None),
    ],
)
async def test_a_key_finds_its_own_caller_and_any_other_text_finds_none(
    tmp_path: Path, key: str, caller: Caller | None
) -> None:
    callers = SettingsCallerDirectory(config_in(tmp_path).callers)

    assert await callers.find_caller(key) == caller


@pytest.mark.parametrize("key", [KEY_OF_ALICE, KEY_OF_THE_REPORT_AGENT, "nobody's"])
async def test_a_key_is_compared_with_every_callers_key_in_constant_time(
    tmp_path: Path, key: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    compared: list[bytes] = []

    def compare(one: bytes, other: bytes) -> bool:
        compared.append(one)
        return hmac.compare_digest(one, other)

    monkeypatch.setattr(parts_from_settings, "compare_digest", compare)
    callers = SettingsCallerDirectory(config_in(tmp_path).callers)

    await callers.find_caller(key)

    # Whichever caller the key belongs to, no comparison is skipped.
    assert sorted(compared) == sorted(
        [KEY_OF_ALICE.encode(), KEY_OF_BOB.encode(), KEY_OF_THE_REPORT_AGENT.encode()]
    )


async def test_a_callers_grants_are_the_ones_of_its_entry_in_the_settings(
    tmp_path: Path,
) -> None:
    access = SettingsAccessPolicy(config_in(tmp_path).callers)

    assert await access.grants_of(AGENT_FOR_ALICE) == (
        Grant("notes", frozenset({"search_notes", "get_note"})),
        Grant("glossary", None),
    )
    assert await access.grants_of(AGENT_FOR_BOB) == (Grant("notes", None),)
    assert await access.grants_of(REPORT_AGENT) == ()
    assert await access.grants_of(A_STRANGER) == ()


@pytest.mark.parametrize(
    ("caller", "tool", "may_call"),
    [
        # A grant that names its tools covers those and no other.
        (AGENT_FOR_ALICE, ToolName("notes", "get_note"), True),
        (AGENT_FOR_ALICE, ToolName("notes", "delete_note"), False),
        # A grant with no `tools` covers every tool of its server.
        (AGENT_FOR_ALICE, ToolName("glossary", "look_up_term"), True),
        (AGENT_FOR_BOB, ToolName("notes", "delete_note"), True),
        (AGENT_FOR_BOB, ToolName("glossary", "look_up_term"), False),
        # The name of a granted tool on another server is not granted.
        (AGENT_FOR_BOB, ToolName("glossary", "get_note"), False),
        (REPORT_AGENT, ToolName("notes", "get_note"), False),
        (A_STRANGER, ToolName("notes", "get_note"), False),
    ],
)
async def test_a_call_is_allowed_only_when_a_grant_of_the_caller_covers_the_tool(
    tmp_path: Path, caller: Caller, tool: ToolName, may_call: bool
) -> None:
    access = SettingsAccessPolicy(config_in(tmp_path).callers)

    assert await access.may_call(caller, tool) is may_call


@pytest.mark.parametrize(
    ("caller", "server_name", "credential"),
    [
        (AGENT_FOR_ALICE, "notes", NOTES_TOKEN_OF_ALICE),
        (AGENT_FOR_BOB, "notes", NOTES_TOKEN_OF_BOB),
        # A grant with no `credential_env` sends none.
        (AGENT_FOR_ALICE, "glossary", None),
        # A caller with no grant on a server has no credential for it.
        (AGENT_FOR_BOB, "glossary", None),
        (REPORT_AGENT, "notes", None),
        (A_STRANGER, "notes", None),
    ],
)
async def test_a_credential_is_the_one_of_the_callers_own_grant_on_the_server(
    tmp_path: Path, caller: Caller, server_name: str, credential: str | None
) -> None:
    credentials = SettingsServerCredentials(config_in(tmp_path).callers)

    assert await credentials.credential_for(caller, server_name) == credential


async def test_an_approved_definition_is_the_one_in_the_approved_tools_file(
    tmp_path: Path,
) -> None:
    approved = FileApprovedTools(config_in(tmp_path).approved_tools)

    assert await approved.approved_definition(ToolName("notes", "get_note")) == GET_NOTE
    assert await approved.approved_definition(ToolName("notes", "delete_note")) is None
    assert await approved.approved_definition(ToolName("glossary", "get_note")) is None
    assert await approved.approved_definition(ToolName("unknown", "get_note")) is None
