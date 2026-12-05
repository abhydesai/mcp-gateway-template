"""Makes the gateway's name for a tool, and splits one into its server and its tool."""

import re

from mcp_gateway.gateway_types import ToolName

SEPARATOR = "__"
# The characters the MCP specification allows in a tool name. The name an agent sees
# is the gateway's, so the rule is checked on that one.
NAME_AN_AGENT_CAN_USE = re.compile(r"[A-Za-z0-9_.-]+")


def gateway_tool_name(tool: ToolName) -> str:
    """Return the name the gateway lists the tool by: `<server>__<tool>`."""
    return f"{tool.server_name}{SEPARATOR}{tool.tool_name}"


def split_gateway_tool_name(name: str) -> ToolName | None:
    """Return the server and the tool a gateway name was made from, or None."""
    # A server name holds no underscore, so the first two underscores end it, whatever
    # underscores the tool's own name holds.
    server_name, separator, tool_name = name.partition(SEPARATOR)
    if not (server_name and separator and tool_name):
        return None
    return ToolName(server_name=server_name, tool_name=tool_name)


def why_an_agent_cannot_use(gateway_name: str) -> str | None:
    """Return None for a gateway name an agent can use, or what is wrong with it."""
    if len(gateway_name) > 128:
        return "is longer than 128 characters"
    if not NAME_AN_AGENT_CAN_USE.fullmatch(gateway_name):
        return 'holds a character other than a letter, a digit, "_", "-" or "."'
    return None
