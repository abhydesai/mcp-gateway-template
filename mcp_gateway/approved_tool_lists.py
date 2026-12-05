"""Reads a server's tool list through the cache and keeps the tools that are approved."""

import logging
from collections.abc import Mapping
from typing import Literal

from mcp_gateway.gateway_types import Caller, Tool, ToolList, ToolName
from mcp_gateway.server_time_limit import answer_in_time
from mcp_gateway.swap_points import GatewayParts

logger = logging.getLogger(__name__)

Approval = Literal["approved", "new", "changed"]


async def approved_tools_of(
    parts: GatewayParts, caller: Caller, server_name: str
) -> tuple[Tool, ...]:
    """Return the tools the server lists for the caller that equal their approved copy."""
    tool_list = parts.tool_lists.get(server_name, caller, parts.clock.now())
    if tool_list is None:
        credential = await parts.credentials.credential_for(caller, server_name)
        tool_list = await _fetch_and_keep(parts, caller, server_name, credential)
    return tuple(
        [
            tool
            for tool in tool_list.tools
            if await _approval_of(parts, server_name, tool) == "approved"
        ]
    )


async def why_a_call_is_not_served(
    parts: GatewayParts, caller: Caller, tool: ToolName, credential: str | None
) -> Literal["unknown_tool", "not_approved"] | None:
    """Return None for a tool the server lists as approved, or the outcome of its call.

    A list that cannot be read raises the server's failure, so the call is not sent
    without the check. `credential` is the one the call is sent with, so the list is
    read and the call is sent under the same credential.
    """
    tool_list = parts.tool_lists.get(tool.server_name, caller, parts.clock.now())
    if tool_list is None:
        tool_list = await _fetch_and_keep(parts, caller, tool.server_name, credential)
    approvals = [
        await _approval_of(parts, tool.server_name, listed)
        for listed in tool_list.tools
        if listed.name == tool.tool_name
    ]
    if not approvals:
        return "unknown_tool"
    return None if "approved" in approvals else "not_approved"


async def _fetch_and_keep(
    parts: GatewayParts, caller: Caller, server_name: str, credential: str | None
) -> ToolList:
    """Fetch the server's list for the caller, keep it and log each withheld tool."""
    # Two requests that miss at the same moment both fetch, and the later list
    # replaces the earlier. A fetch that raises keeps nothing.
    server = parts.tool_servers[server_name]
    tool_list = await answer_in_time(server, server.list_tools(credential))
    # Kept before the approval lookups below, so the time they take does not add to
    # the list's lifetime.
    parts.tool_lists.put(server_name, caller, tool_list, parts.clock.now())
    for tool in tool_list.tools:
        approval = await _approval_of(parts, server_name, tool)
        if approval != "approved":
            # `%r`, because the name is text the server chose.
            logger.warning(
                "A tool is withheld: server %s, tool %r, %s.",
                server_name,
                tool.name,
                approval,
            )
    return tool_list


async def _approval_of(parts: GatewayParts, server_name: str, tool: Tool) -> Approval:
    approved = await parts.approved.approved_definition(ToolName(server_name, tool.name))
    if approved is None:
        return "new"
    return "approved" if _equal_as_json(approved, tool.definition) else "changed"


def _equal_as_json(one: object, other: object) -> bool:
    """Say whether two values read from JSON are the same JSON value."""
    # Python counts `True == 1`, and JSON does not.
    if isinstance(one, bool) or isinstance(other, bool):
        return one is other
    if isinstance(one, Mapping) and isinstance(other, Mapping):
        return one.keys() == other.keys() and all(
            _equal_as_json(value, other[key]) for key, value in one.items()
        )
    if isinstance(one, list) and isinstance(other, list):
        return len(one) == len(other) and all(map(_equal_as_json, one, other))
    return one == other
