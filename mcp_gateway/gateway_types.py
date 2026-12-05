"""The data that moves through one request: callers, servers, grants, tools, records."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

Outcome = Literal[
    "allowed",  # written before a call is sent
    "ok",
    "tool_error",
    "input_required",
    "invalid_request",
    "rate_limited",
    "unknown_method",
    "unknown_tool",
    "refused",  # no grant
    "not_approved",  # a new or changed definition
    "not_recorded",  # the `allowed` record could not be written, so the call was not sent
    "server_failed",
    "server_timeout",
    "server_error",  # the server answered the call with a JSON-RPC error
    "cancelled",  # the request was cancelled before it ended
    "gateway_failed",  # an error the gateway did not expect
]


@dataclass(frozen=True)
class Caller:
    agent: str
    person: str | None  # the person the agent acts for


@dataclass(frozen=True)
class Server:
    name: str
    url: str
    timeout_seconds: float


@dataclass(frozen=True)
class Grant:
    server_name: str
    tool_names: frozenset[str] | None  # None grants every tool of the server


@dataclass(frozen=True)
class ToolName:
    server_name: str
    tool_name: str  # the name the server knows the tool by


@dataclass(frozen=True)
class Tool:
    name: str  # the name the server knows the tool by
    definition: Mapping[str, object]  # the tool object as the server gave it


@dataclass(frozen=True)
class ToolList:
    tools: tuple[Tool, ...]
    seconds_to_live: float  # from the server's `ttlMs`
    same_for_every_caller: bool  # the server's `cacheScope` is "public"


@dataclass(frozen=True)
class ToolCallResult:
    body: Mapping[str, object]  # the result object as the server gave it
    kind: Literal["complete", "tool_error", "input_required"]


@dataclass(frozen=True)
class CallRecord:
    at: str  # the time of day in UTC, such as "2026-12-04T10:30:00Z"
    request_id: str  # made by the gateway; the same on both records of one call
    agent: str
    person: str  # "" for an agent that acts for nobody
    method: str  # the method the caller sent, or "" (refused by the request check)
    server_name: str  # "" unless the request called a tool on one of the servers
    tool_name: str  # the name the server knows the tool by, or ""
    outcome: Outcome
    duration_ms: int
