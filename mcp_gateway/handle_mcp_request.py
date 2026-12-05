"""Handles one MCP request: caller, request check, rate limit, method and record."""

import logging
import uuid
from collections.abc import Mapping

from mcp_gateway.gateway_errors import (
    GatewayError,
    HeaderMismatchError,
    InvalidGatewayKeyError,
    InvalidJsonError,
    InvalidParamsError,
    InvalidRequestError,
    RateLimitedError,
    UnknownMethodError,
    UnsupportedProtocolVersionError,
)
from mcp_gateway.gateway_types import Caller, CallRecord, Outcome
from mcp_gateway.read_mcp_request import PROTOCOL_VERSION, McpRequest, read_mcp_request
from mcp_gateway.swap_points import GatewayParts

logger = logging.getLogger(__name__)

REFUSED_BY_THE_REQUEST_CHECK = (
    InvalidJsonError,
    InvalidRequestError,
    InvalidParamsError,
    UnsupportedProtocolVersionError,
    HeaderMismatchError,
)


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

    record_id = uuid.uuid4().hex
    request: McpRequest | None = None
    try:
        # The request check comes before the rate limit, so a request it refuses takes
        # nothing from the caller's limit.
        request = read_mcp_request(headers, raw_body)
        if not await parts.rate_limiter.allow(caller):
            raise RateLimitedError("The caller is over its rate limit.")
        result = _answer(request)
    except Exception as error:
        if isinstance(error, GatewayError) and request is not None:
            # The error answer repeats the id, so the caller can match it to its request.
            error.request_id = request.id
        await _record(parts, caller, record_id, request, _outcome_of(error), started)
        raise
    await _record(parts, caller, record_id, request, "ok", started)
    return {"jsonrpc": "2.0", "id": request.id, "result": result}


def _answer(request: McpRequest) -> Mapping[str, object]:
    if request.method == "server/discover":
        return _discover_result()
    if request.method == "tools/list":
        # Not an unknown method: the gateway serves it once build step 6 is done.
        raise NotImplementedError("tools/list is built in build step 6.")
    if request.method == "tools/call":
        raise NotImplementedError("tools/call is built in build step 5.")
    raise UnknownMethodError("The gateway does not answer this method.")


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
    return "gateway_failed"


async def _record(
    parts: GatewayParts,
    caller: Caller,
    record_id: str,
    request: McpRequest | None,
    outcome: Outcome,
    started: float,
) -> None:
    """Write the last record. A failing recorder is logged and does not stop the reply."""
    record = CallRecord(
        at=parts.clock.utc_now().strftime("%Y-%m-%dT%H:%M:%SZ"),
        request_id=record_id,
        agent=caller.agent,
        person=caller.person or "",
        method=request.method if request else "",
        server_name="",
        tool_name="",
        outcome=outcome,
        duration_ms=round((parts.clock.now() - started) * 1000),
    )
    try:
        await parts.recorder.record(record)
    except Exception:
        logger.exception("The call recorder failed.")
