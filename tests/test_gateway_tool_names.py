"""Gateway tool names: rule 13, and the names that are not a gateway tool name."""

import pytest

from mcp_gateway.gateway_tool_names import gateway_tool_name, split_gateway_tool_name
from mcp_gateway.gateway_types import ToolName


@pytest.mark.parametrize(
    "tool",
    [
        ToolName("notes", "search_notes"),
        ToolName("git-hub2", "create_issue"),
        ToolName("notes", "get__note"),
        ToolName("notes", "_private"),
        ToolName("notes", "notes__search"),
        ToolName("notes", "look.up-term"),
    ],
)
def test_a_gateway_tool_name_splits_back_into_its_server_and_its_tool(
    tool: ToolName,
) -> None:
    assert split_gateway_tool_name(gateway_tool_name(tool)) == tool


def test_a_gateway_tool_name_is_the_server_two_underscores_and_the_tool() -> None:
    assert gateway_tool_name(ToolName("github", "create_issue")) == "github__create_issue"


@pytest.mark.parametrize("name", ["search_notes", "__search_notes", "notes__", "__", ""])
def test_a_name_with_no_server_or_no_tool_is_not_a_gateway_tool_name(name: str) -> None:
    assert split_gateway_tool_name(name) is None
