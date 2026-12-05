"""The approval command: writes a server's tool list into the approved tools file."""

import argparse
import asyncio
import json
import os
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

import httpx

from mcp_gateway.approved_tool_lists import equal_as_json
from mcp_gateway.approved_tools_file import load_approved_tools_file
from mcp_gateway.gateway_errors import ApprovalError, GatewayError, SettingsError
from mcp_gateway.gateway_from_settings import (
    DEFAULT_SETTINGS_FILE,
    build_gateway_parts,
    http_client_for_servers,
)
from mcp_gateway.gateway_settings import GatewayConfig, load_gateway_config
from mcp_gateway.gateway_tool_names import gateway_tool_name, why_an_agent_cannot_use
from mcp_gateway.gateway_types import Caller, Tool, ToolName
from mcp_gateway.server_time_limit import answer_in_time


@dataclass(frozen=True)
class ApprovalChanges:
    """The tools of one server whose approval the command changed, by their names."""

    added: tuple[str, ...]
    changed: tuple[str, ...]
    removed: tuple[str, ...]


async def approve_tools(
    config: GatewayConfig,
    server_name: str,
    caller: Caller,
    file: Path,
    http_client: httpx.AsyncClient,
) -> ApprovalChanges:
    """Write the tools the server lists for the caller as the server's part of `file`.

    Raises ApprovalError, and leaves the file as it was, for a server or a caller the
    settings do not hold, a caller with no grant on the server, and a list with a
    tool the gateway could not serve. A server that fails or does not answer in time
    raises its own GatewayError, and the file is as it was then too.
    """
    parts = build_gateway_parts(config, http_client)
    if server_name not in parts.tool_servers:
        raise ApprovalError(f'The settings hold no server "{server_name}".')
    grants = await parts.access.grants_of(caller)
    if server_name not in [grant.server_name for grant in grants]:
        # Also a caller the settings do not hold. Without a grant the list would be
        # read with no credential, and not as any caller of the gateway sees it.
        raise ApprovalError(
            f'The settings give this caller no grant on the server "{server_name}".'
        )
    credential = await parts.credentials.credential_for(caller, server_name)
    server = parts.tool_servers[server_name]
    listed = (await answer_in_time(server, server.list_tools(credential))).tools
    definitions = _definitions_to_approve(server_name, listed)
    # The file is read now, and not taken from the settings loaded earlier, so a
    # server approved since then keeps its part.
    on_file = load_approved_tools_file(file)
    approved = on_file.get(server_name, {})
    _write_approved_tools(file, {**on_file, server_name: definitions})
    return ApprovalChanges(
        added=tuple(name for name in definitions if name not in approved),
        changed=tuple(
            name
            for name, definition in definitions.items()
            if name in approved and not equal_as_json(approved[name], definition)
        ),
        removed=tuple(name for name in approved if name not in definitions),
    )


def _definitions_to_approve(
    server_name: str, listed: Sequence[Tool]
) -> dict[str, Mapping[str, object]]:
    """Return each listed tool's definition by its name, in the order of the names."""
    definitions: dict[str, Mapping[str, object]] = {}
    for tool in sorted(listed, key=lambda tool: tool.name):
        gateway_name = gateway_tool_name(ToolName(server_name, tool.name))
        fault = why_an_agent_cannot_use(gateway_name)
        if fault is not None:
            # `!r`, because the name is text the server chose.
            raise ApprovalError(
                f"The tool {tool.name!r} is refused: its gateway name {fault}."
            )
        if tool.name in definitions:
            # The file holds one definition per name, and which of the two a person
            # approved would not show in it.
            raise ApprovalError(f"The server lists the tool {tool.name!r} twice.")
        definitions[tool.name] = tool.definition
    return definitions


def _write_approved_tools(
    file: Path, servers: Mapping[str, Mapping[str, Mapping[str, object]]]
) -> None:
    # Keys in order and one value per line, so the change is small to review and a
    # server that only reorders the keys of a definition changes nothing.
    #
    # Left out on purpose: the ways the write itself can fail. The command does not
    # try to cover them. A disk that is full, a file that cannot be written, or a
    # definition whose text cannot be written as UTF-8, such as a description a
    # server cut in the middle of an emoji, can leave the file empty or cut short.
    # The file is in git: restore it from there and run the command again.
    text = json.dumps(servers, indent=2, sort_keys=True, ensure_ascii=False)
    file.write_text(text + "\n", encoding="utf-8")


async def _approve_with_a_client(
    config: GatewayConfig, server_name: str, caller: Caller
) -> ApprovalChanges:
    async with http_client_for_servers() as http_client:
        return await approve_tools(
            config, server_name, caller, config.approved_tools_file, http_client
        )


def main(arguments: Sequence[str] | None = None) -> int:
    """Run the command, print what changed and return the exit code."""
    parser = argparse.ArgumentParser(
        prog="python -m mcp_gateway.approve_tools",
        description="Approve the tools a server lists now, as one caller sees them. "
        "The settings file is the one GATEWAY_CONFIG names, or ./gateway.toml.",
    )
    parser.add_argument("--server", required=True, help="the server's name")
    parser.add_argument("--agent", required=True, help="the agent of the caller")
    parser.add_argument("--person", help="the person the agent acts for, if any")
    asked = parser.parse_args(arguments)
    path = Path(os.environ.get("GATEWAY_CONFIG", DEFAULT_SETTINGS_FILE))
    try:
        config = load_gateway_config(path, os.environ)
        changes = asyncio.run(
            _approve_with_a_client(
                config, asked.server, Caller(asked.agent, asked.person)
            )
        )
    except (SettingsError, ApprovalError, GatewayError) as error:
        # A GatewayError is a server that failed or timed out. Its text is the
        # gateway's own and holds nothing the server sent.
        print(f"Nothing was written. {error}", file=sys.stderr)
        return 1
    for words, names in (
        ("Added", changes.added),
        ("Changed", changes.changed),
        ("Removed", changes.removed),
    ):
        print(f"{words}: {', '.join(names) if names else 'none'}")
    print(f"Wrote the tools of {asked.server} to {config.approved_tools_file}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
