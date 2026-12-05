"""Makes the gateway's name for a tool, and splits one into its server and its tool."""

from mcp_gateway.gateway_types import ToolName

SEPARATOR = "__"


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
