"""Holds one wait on a tool server to the server's time limit."""

import asyncio
from collections.abc import Awaitable

from mcp_gateway.gateway_errors import ServerTimeoutError
from mcp_gateway.swap_points import ToolServer


async def answer_in_time[Answer](server: ToolServer, answer: Awaitable[Answer]) -> Answer:
    """Return the server's answer, or raise ServerTimeoutError after its time limit."""
    # The limit is set here and not in a server client, so it holds for any
    # implementation of `ToolServer`. Each wait gets the full limit: the list read of
    # a call's approval check does not shorten the time the call has.
    #
    # Left out on purpose: a `ToolServer` that does not keep to its protocol. One that
    # holds the event loop past the limit, or catches the limit's cancellation and
    # then returns, has its result returned. The gateway does not guard against the
    # ways an implementation could break its protocol.
    deadline = asyncio.timeout(server.timeout_seconds)
    try:
        async with deadline:
            return await answer
    except Exception:
        # Once the limit has passed, whatever the wait raised counts as the timeout.
        # Before it, a TimeoutError the server raised itself is a fault in it.
        if not deadline.expired():
            raise
        raise ServerTimeoutError("The server did not answer in time.") from None
