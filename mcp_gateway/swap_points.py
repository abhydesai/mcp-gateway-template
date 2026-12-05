"""The swap points: each part of the gateway that another implementation can replace.

The gateway trusts an implementation to do what its protocol says here: to return, or
to raise an `Exception`, and to let the cancellation of its own call through. The
request handler does not guard against an implementation that does otherwise, such as
one that never returns, holds the event loop or raises `CancelledError` itself. Those
are faults to fix in that implementation.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from mcp_gateway.gateway_types import (
    Caller,
    CallRecord,
    Grant,
    ToolCallResult,
    ToolList,
    ToolName,
)
from mcp_gateway.tool_list_cache import ToolListCache


class CallerDirectory(Protocol):
    async def find_caller(self, gateway_key: str) -> Caller | None:
        """Return the caller the key belongs to, or None for a key nobody has."""
        ...


class AccessPolicy(Protocol):
    async def grants_of(self, caller: Caller) -> tuple[Grant, ...]:
        """Return the caller's grants, one per server at most."""
        ...

    async def may_call(self, caller: Caller, tool: ToolName) -> bool:
        """Say whether a grant of the caller covers the tool."""
        ...


class ServerCredentials(Protocol):
    async def credential_for(self, caller: Caller, server_name: str) -> str | None:
        """Return the caller's credential on the server, or None to send none."""
        ...


class ApprovedTools(Protocol):
    async def approved_definition(self, tool: ToolName) -> Mapping[str, object] | None:
        """Return the approved definition of the tool, or None if it has none."""
        ...


class ToolServer(Protocol):
    @property
    def timeout_seconds(self) -> float:
        """Return how long the gateway waits for one list or one call of the server."""
        ...

    async def list_tools(self, credential: str | None) -> ToolList:
        """Return every tool the server lists for the credential, all pages read.

        This and `call_tool` raise `ServerFailedError` or `ServerTimeoutError` for a
        failure of the server.
        """
        ...

    async def call_tool(
        self,
        tool_name: str,
        params: Mapping[str, object],
        param_headers: Mapping[str, str],
        credential: str | None,
    ) -> ToolCallResult:
        """Send one call to the server and return its result as it came.

        `params` holds the tool's own name. `param_headers` are the caller's
        `Mcp-Param-` headers, sent on unchanged. A JSON-RPC error the server answers
        the call with is raised as `ServerAnsweredWithErrorError`, with its code.
        """
        ...


class RateLimiter(Protocol):
    async def allow(self, caller: Caller) -> bool:
        """Take one request from the caller's limit, or return False if none is left."""
        ...


class CallRecorder(Protocol):
    async def record(self, call: CallRecord) -> None:
        """Write the record, or raise if it cannot be written."""
        ...


class Clock(Protocol):
    def now(self) -> float:
        """Return seconds that only count up, for durations and the rate limiter."""
        ...

    def utc_now(self) -> datetime:
        """Return the time of day in UTC, for the record."""
        ...


@dataclass(frozen=True)
class GatewayParts:
    """One implementation of each swap point the request handler uses."""

    callers: CallerDirectory
    access: AccessPolicy
    credentials: ServerCredentials
    approved: ApprovedTools
    tool_servers: Mapping[str, ToolServer]  # by server name
    tool_lists: ToolListCache
    rate_limiter: RateLimiter
    recorder: CallRecorder
    clock: Clock
