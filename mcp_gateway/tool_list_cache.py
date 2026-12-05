"""Keeps each server's tool list in memory for the lifetime the server gives."""

from mcp_gateway.gateway_types import Caller, ToolList

LONGEST_SECONDS_TO_LIVE = 60.0


class ToolListCache:
    """The tool lists of this copy of the gateway, by server and, if needed, caller."""

    def __init__(self) -> None:
        # By server name, then by caller. The caller is None for a list the server
        # gives every caller.
        self._kept: dict[str, dict[Caller | None, tuple[ToolList, float]]] = {}

    def get(self, server_name: str, caller: Caller, now: float) -> ToolList | None:
        """Return the list kept for the caller on the server, or None if none is live."""
        of_the_server = self._kept.get(server_name, {})
        for key in (None, caller):
            kept = of_the_server.get(key)
            if kept is None:
                continue
            tool_list, kept_until = kept
            if now < kept_until:
                return tool_list
            del of_the_server[key]
        return None

    def put(
        self, server_name: str, caller: Caller, tool_list: ToolList, now: float
    ) -> None:
        """Keep the list until its lifetime ends, for the callers the server names."""
        seconds = min(tool_list.seconds_to_live, LONGEST_SECONDS_TO_LIVE)
        # The later list replaces the earlier, also when the later one is not kept, so
        # `get` cannot serve the earlier list after it. A list for every caller
        # replaces the list of each caller: otherwise, once it is dropped in turn,
        # `get` would serve another caller the older list still kept under its key.
        of_the_server = self._kept.setdefault(server_name, {})
        if tool_list.same_for_every_caller:
            of_the_server.clear()
        else:
            of_the_server.pop(None, None)
            of_the_server.pop(caller, None)
        if not seconds > 0:
            return
        # A list the server does not mark as the same for every caller was made for
        # this caller's credential, so no other caller is served it.
        key = None if tool_list.same_for_every_caller else caller
        of_the_server[key] = (tool_list, now + seconds)
