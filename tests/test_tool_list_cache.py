"""The tool list cache: a later list of a server replaces the earlier one."""

import pytest

from mcp_gateway.gateway_types import ToolList
from mcp_gateway.tool_list_cache import ToolListCache
from tests.made_up_parts import AGENT_FOR_BOB, made_up_tool


def a_list(
    *tool_names: str, seconds_to_live: float, same_for_every_caller: bool
) -> ToolList:
    return ToolList(
        tools=tuple(made_up_tool(name) for name in tool_names),
        seconds_to_live=seconds_to_live,
        same_for_every_caller=same_for_every_caller,
    )


def test_a_later_list_for_one_caller_replaces_an_earlier_list_for_every_caller() -> None:
    cache = ToolListCache()
    earlier = a_list("get_note", seconds_to_live=30, same_for_every_caller=True)
    later = a_list(
        "get_note", "search_notes", seconds_to_live=30, same_for_every_caller=False
    )

    cache.put("notes", AGENT_FOR_BOB, earlier, now=1000.0)
    cache.put("notes", AGENT_FOR_BOB, later, now=1001.0)

    assert cache.get("notes", AGENT_FOR_BOB, now=1002.0) is later


def test_a_later_list_for_every_caller_replaces_an_earlier_list_for_one_caller() -> None:
    cache = ToolListCache()
    earlier = a_list("get_note", seconds_to_live=30, same_for_every_caller=False)
    later = a_list("search_notes", seconds_to_live=5, same_for_every_caller=True)

    cache.put("notes", AGENT_FOR_BOB, earlier, now=1000.0)
    cache.put("notes", AGENT_FOR_BOB, later, now=1001.0)

    # After the later list's lifetime, the earlier one is not served again.
    assert cache.get("notes", AGENT_FOR_BOB, now=1010.0) is None


@pytest.mark.parametrize("earlier_is_the_same_for_every_caller", [True, False])
def test_a_later_list_with_no_lifetime_drops_the_earlier_list_and_is_not_kept(
    earlier_is_the_same_for_every_caller: bool,
) -> None:
    cache = ToolListCache()
    earlier = a_list(
        "get_note",
        seconds_to_live=30,
        same_for_every_caller=earlier_is_the_same_for_every_caller,
    )
    later = a_list("search_notes", seconds_to_live=0, same_for_every_caller=False)

    cache.put("notes", AGENT_FOR_BOB, earlier, now=1000.0)
    cache.put("notes", AGENT_FOR_BOB, later, now=1001.0)

    assert cache.get("notes", AGENT_FOR_BOB, now=1002.0) is None
