"""Handles one MCP request: caller, request check, rate limit, method and records."""

import asyncio
import logging
import uuid
from collections.abc import Mapping
from dataclasses import dataclass

from mcp_gateway.approved_tool_lists import approved_tools_of, why_a_call_is_not_served
from mcp_gateway.error_without_its_text import without_its_text
from mcp_gateway.gateway_errors import (
    CallNotRecordedError,
    GatewayError,
    HeaderMismatchError,
    InvalidGatewayKeyError,
    InvalidJsonError,
    InvalidParamsError,
    InvalidRequestError,
    RateLimitedError,
    ServerAnsweredWithErrorError,
    ServerFailedError,
    ServerTimeoutError,
    UnknownMethodError,
    UnknownToolError,
    UnsupportedProtocolVersionError,
)
from mcp_gateway.gateway_tool_names import gateway_tool_name, split_gateway_tool_name
from mcp_gateway.gateway_types import (
    Caller,
    CallRecord,
    Grant,
    Outcome,
    ToolCallResult,
    ToolName,
)
from mcp_gateway.read_mcp_request import PROTOCOL_VERSION, McpRequest, read_mcp_request
from mcp_gateway.server_time_limit import answer_in_time
from mcp_gateway.swap_points import GatewayParts

logger = logging.getLogger(__name__)

REFUSED_BY_THE_REQUEST_CHECK = (
    InvalidJsonError,
    InvalidRequestError,
    InvalidParamsError,
    UnsupportedProtocolVersionError,
    HeaderMismatchError,
)


@dataclass
class _RequestSoFar:
    """What the records of one request say, filled in as the request goes on."""

    caller: Caller
    record_id: str
    started: float
    method: str = ""
    tool: ToolName | None = None  # set once a call names a tool on one of the servers
    refused_as: Outcome | None = None  # why a call got the answer of an unknown tool


async def handle_mcp_request(
    parts: GatewayParts,
    gateway_key: str | None,
    headers: Mapping[str, str],
    raw_body: bytes,
) -> Mapping[str, object]:
    """Answer one request, and write one record of how it ended if its caller is known."""
    started = parts.clock.now()
    # The key comes first: a request with no known key is refused before its body is
    # read, reaches no other part and writes no record.
    caller = await parts.callers.find_caller(gateway_key) if gateway_key else None
    if caller is None:
        raise InvalidGatewayKeyError("The gateway key is missing or unknown.")

    so_far = _RequestSoFar(caller=caller, record_id=uuid.uuid4().hex, started=started)
    request: McpRequest | None = None
    try:
        # The request check comes before the rate limit, so a request it refuses takes
        # nothing from the caller's limit.
        request = read_mcp_request(headers, raw_body)
        so_far.method = request.method
        if request.method == "tools/call":
            # Before the rate limit, so the record of a rate-limited call names its tool.
            so_far.tool = _tool_on_a_server(parts, request)
        if not await parts.rate_limiter.allow(caller):
            raise RateLimitedError("The caller is over its rate limit.")
        outcome: Outcome = "ok"
        if request.method == "tools/call":
            called = await _call_tool(parts, so_far, request.params, headers)
            # The result is returned unread, but for the kind that the record names.
            result = called.body
            outcome = "ok" if called.kind == "complete" else called.kind
        elif request.method == "tools/list":
            result = await _list_tools(parts, caller)
        else:
            result = _answer(request)
    except Exception as error:
        if isinstance(error, GatewayError) and request is not None:
            # The error answer repeats the id, so the caller can match it to its request.
            error.request_id = request.id
        await _write_last_record(parts, so_far, so_far.refused_as or _outcome_of(error))
        raise
    except asyncio.CancelledError:
        # A cancelled call may already have reached its server, so it still gets its
        # last record. `CancelledError` is not an `Exception`. A request cancelled
        # while one of the other two writes below runs is not caught here: that write
        # is finished and is its last record.
        await _write_last_record(parts, so_far, "cancelled")
        raise
    await _write_last_record(parts, so_far, outcome)
    return {"jsonrpc": "2.0", "id": request.id, "result": result}


def _answer(request: McpRequest) -> Mapping[str, object]:
    if request.method == "server/discover":
        return _discover_result()
    raise UnknownMethodError("The gateway does not answer this method.")


async def _list_tools(parts: GatewayParts, caller: Caller) -> Mapping[str, object]:
    """Return the caller's granted and approved tools from every server, as one page."""
    grants = sorted(
        await parts.access.grants_of(caller), key=lambda grant: grant.server_name
    )
    # Read at the same time, so the slowest server sets how long the list takes.
    tools_of_each_server = await asyncio.gather(
        *(_granted_tools_of(parts, caller, grant) for grant in grants)
    )
    return {
        "resultType": "complete",
        "tools": [tool for tools in tools_of_each_server for tool in tools],
        # The list depends on the caller, so nobody else may keep it.
        "ttlMs": 0,
        "cacheScope": "private",
    }


async def _granted_tools_of(
    parts: GatewayParts, caller: Caller, grant: Grant
) -> list[Mapping[str, object]]:
    """Return one server's tools for the list, or none if the server cannot be read."""
    server_name = grant.server_name
    try:
        approved = await approved_tools_of(parts, caller, server_name)
    except Exception as error:
        # One broken server does not empty the list of the others. The error's own
        # text may hold the server's reply or a credential, so it is not logged.
        logger.error(
            "The tool list of the server %s could not be read.",
            server_name,
            exc_info=without_its_text(error),
        )
        return []
    return [
        # As the server gave it, but for the name.
        {**tool.definition, "name": gateway_tool_name(ToolName(server_name, tool.name))}
        for tool in approved
        if grant.tool_names is None or tool.name in grant.tool_names
    ]


def _tool_on_a_server(parts: GatewayParts, request: McpRequest) -> ToolName | None:
    """Return the tool a call names, or None if the name has no server of the gateway."""
    # `read_mcp_request` has checked that the name is text.
    tool = split_gateway_tool_name(str(request.params["name"]))
    if tool is None or tool.server_name not in parts.tool_servers:
        return None
    return tool


async def _call_tool(
    parts: GatewayParts,
    so_far: _RequestSoFar,
    params: Mapping[str, object],
    headers: Mapping[str, str],
) -> ToolCallResult:
    """Check one tool call, record that it was allowed and send it to its server."""
    tool = so_far.tool
    if tool is None:
        raise _unknown_tool(so_far, "unknown_tool")
    if not await parts.access.may_call(so_far.caller, tool):
        raise _unknown_tool(so_far, "refused")
    # Looked up once, so the list of the approval check is read with the credential
    # the call is sent with.
    credential = await parts.credentials.credential_for(so_far.caller, tool.server_name)
    # After the access check, so a caller with no grant has no list read for it.
    not_served_as = await why_a_call_is_not_served(parts, so_far.caller, tool, credential)
    if not_served_as is not None:
        raise _unknown_tool(so_far, not_served_as)
    try:
        await parts.recorder.record(_record_of(parts, so_far, "allowed"))
    except Exception as error:
        # The error's own text is not logged, as for a failed list read.
        logger.error(
            "The record that a call was allowed could not be written.",
            exc_info=without_its_text(error),
        )
        raise CallNotRecordedError(
            "The call could not be recorded, so it was not sent."
        ) from None
    # Sent once, with no retry: a tool call may already have changed something. That
    # holds for a call that ran out of time too.
    server = parts.tool_servers[tool.server_name]
    return await answer_in_time(
        server,
        server.call_tool(
            tool.tool_name,
            {**params, "name": tool.tool_name},
            _param_headers(headers),
            credential,
        ),
    )


def _unknown_tool(so_far: _RequestSoFar, outcome: Outcome) -> UnknownToolError:
    """Return the one answer for a tool that is unknown, not granted or not approved."""
    # The caller gets the same answer either way. Only the record holds the reason.
    so_far.refused_as = outcome
    return UnknownToolError("Unknown tool.")


def _param_headers(headers: Mapping[str, str]) -> dict[str, str]:
    return {
        name: value
        for name, value in headers.items()
        if name.lower().startswith("mcp-param-")
    }


def _discover_result() -> Mapping[str, object]:
    # The answer holds nothing about the caller and changes only with the gateway's
    # code, so any caller may keep it, for an hour.
    return {
        "resultType": "complete",
        "supportedVersions": [PROTOCOL_VERSION],
        "capabilities": {"tools": {}},
        "ttlMs": 3_600_000,
        "cacheScope": "public",
    }


def _outcome_of(error: Exception) -> Outcome:
    if isinstance(error, REFUSED_BY_THE_REQUEST_CHECK):
        return "invalid_request"
    if isinstance(error, RateLimitedError):
        return "rate_limited"
    if isinstance(error, UnknownMethodError):
        return "unknown_method"
    if isinstance(error, CallNotRecordedError):
        return "not_recorded"
    if isinstance(error, ServerTimeoutError):
        return "server_timeout"
    if isinstance(error, ServerFailedError):
        return "server_failed"
    if isinstance(error, ServerAnsweredWithErrorError):
        return "server_error"
    return "gateway_failed"


def _record_of(
    parts: GatewayParts, so_far: _RequestSoFar, outcome: Outcome
) -> CallRecord:
    return CallRecord(
        at=parts.clock.utc_now().strftime("%Y-%m-%dT%H:%M:%SZ"),
        request_id=so_far.record_id,
        agent=so_far.caller.agent,
        person=so_far.caller.person or "",
        method=so_far.method,
        server_name=so_far.tool.server_name if so_far.tool else "",
        tool_name=so_far.tool.tool_name if so_far.tool else "",
        outcome=outcome,
        duration_ms=round((parts.clock.now() - so_far.started) * 1000),
    )


async def _write_last_record(
    parts: GatewayParts, so_far: _RequestSoFar, outcome: Outcome
) -> None:
    """Write the last record to its end, also if the request is cancelled meanwhile."""
    # The write runs as a task of its own, so cancelling the request does not stop it.
    # It is started once: a request cancelled during it keeps the record being written
    # and gets no second one.
    #
    # Left out on purpose: a `CallRecorder` that does not keep to its protocol. One
    # that never returns holds its request, and one that raises `CancelledError`
    # itself ends the request as cancelled.
    #
    # Also left out: a request cancelled again on each pass of the event loop, as an
    # anyio cancel scope does (Starlette's `BaseHTTPMiddleware` runs a request in
    # one). The loop below then turns once a pass until the record is written. The
    # app has no such middleware.
    write = asyncio.create_task(_write_or_log(parts, so_far, outcome))
    cancelled = False
    while not write.done():
        try:
            await asyncio.shield(write)
        except asyncio.CancelledError:
            # The request waits for its record, then ends as cancelled.
            cancelled = True
    if cancelled:
        raise asyncio.CancelledError


async def _write_or_log(
    parts: GatewayParts, so_far: _RequestSoFar, outcome: Outcome
) -> None:
    """Write the record. A failing recorder is logged and does not stop the reply."""
    try:
        await parts.recorder.record(_record_of(parts, so_far, outcome))
    except Exception as error:
        logger.error("The call recorder failed.", exc_info=without_its_text(error))
