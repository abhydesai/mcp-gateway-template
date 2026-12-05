"""Keeps each server's tool list in memory for the lifetime the server gives."""

from mcp_gateway.gateway_types import Caller, ToolList

LONGEST_SECONDS_TO_LIVE = 60.0


class ToolListCache:
    """The tool lists of this copy of the gateway, by server and, if needed, caller."""

    def __init__(self) -> None:
        # The caller is None for a list the server gives every caller.
        self._kept: dict[tuple[str, Caller | None], tuple[ToolList, float]] = {}

    def get(self, server_name: str, caller: Caller, now: float) -> ToolList | None:
        """Return the list kept for the caller on the server, or None if none is live."""
        for key in ((server_name, None), (server_name, caller)):
            kept = self._kept.get(key)
            if kept is None:
                continue
            tool_list, kept_until = kept
            if now < kept_until:
                return tool_list
            del self._kept[key]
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
        replaced = [
            key
            for key in self._kept
            if key[0] == server_name
            and (tool_list.same_for_every_caller or key[1] in (None, caller))
        ]
        for key in replaced:
            del self._kept[key]
        if not seconds > 0:
            return
        # A list the server does not mark as the same for every caller was made for
        # this caller's credential, so no other caller is served it.
        key = (server_name, None if tool_list.same_for_every_caller else caller)
        self._kept[key] = (tool_list, now + seconds)
