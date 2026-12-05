"""The swap points: each part of the gateway that another implementation can replace."""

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


class CallerDirectory(Protocol):
    async def find_caller(self, gateway_key: str) -> Caller | None: ...


class AccessPolicy(Protocol):
    async def grants_of(self, caller: Caller) -> tuple[Grant, ...]: ...
    async def may_call(self, caller: Caller, tool: ToolName) -> bool: ...


class ServerCredentials(Protocol):
    async def credential_for(self, caller: Caller, server_name: str) -> str | None: ...


class ApprovedTools(Protocol):
    async def approved_definition(
        self, tool: ToolName
    ) -> Mapping[str, object] | None: ...


class ToolServer(Protocol):
    async def list_tools(self, credential: str | None) -> ToolList: ...
    async def call_tool(
        self, tool_name: str, params: Mapping[str, object], credential: str | None
    ) -> ToolCallResult: ...


class RateLimiter(Protocol):
    async def allow(self, caller: Caller) -> bool: ...


class CallRecorder(Protocol):
    async def record(self, call: CallRecord) -> None: ...


class Clock(Protocol):
    def now(self) -> float:
        """Return seconds that only count up, for durations and the rate limiter."""
        ...

    def utc_now(self) -> datetime:
        """Return the time of day in UTC, for the record."""
        ...


@dataclass(frozen=True)
class GatewayParts:
    """One implementation of each swap point the request handler uses.

    It holds the parts of the methods built so far. `AccessPolicy`, `ServerCredentials`,
    `ApprovedTools` and the `ToolServer` of each server are added with `tools/call` and
    `tools/list`.
    """

    callers: CallerDirectory
    rate_limiter: RateLimiter
    recorder: CallRecorder
    clock: Clock
