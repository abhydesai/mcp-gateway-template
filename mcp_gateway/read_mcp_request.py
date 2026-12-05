"""Reads one MCP request: the JSON-RPC body, the version and the headers against it."""

import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from mcp_gateway.gateway_errors import (
    GatewayError,
    HeaderMismatchError,
    InvalidJsonError,
    InvalidParamsError,
    InvalidRequestError,
    UnsupportedProtocolVersionError,
)

PROTOCOL_VERSION = "2026-07-28"
META_PROTOCOL_VERSION = "io.modelcontextprotocol/protocolVersion"
META_CLIENT_CAPABILITIES = "io.modelcontextprotocol/clientCapabilities"


@dataclass(frozen=True)
class McpRequest:
    id: str | int
    method: str
    params: Mapping[str, object]  # as the caller sent them, `_meta` included


def read_mcp_request(headers: Mapping[str, str], raw_body: bytes) -> McpRequest:
    """Read and check one request, or raise the GatewayError that refuses it."""
    try:
        body = json.loads(raw_body, parse_constant=_refuse_constant)
    # A body nested very deep ends in RecursionError and not in a JSON error.
    except (ValueError, RecursionError):
        raise InvalidJsonError("The body is not valid JSON.") from None
    if not isinstance(body, dict):
        raise InvalidRequestError("The body must be one JSON-RPC request.")
    request_id = body.get("id")
    # In Python true is an int, so a boolean is refused by name.
    has_id = isinstance(request_id, (str, int)) and not isinstance(request_id, bool)
    try:
        if not has_id:
            raise InvalidRequestError("`id` must be a string or a whole number.")
        method = _method(body)
        params = _checked_params(_lower_case_names(headers), method, body.get("params"))
    except GatewayError as error:
        # The error answer repeats the id, so the caller can match it to its request.
        error.request_id = request_id if has_id else None
        raise
    return McpRequest(id=request_id, method=method, params=params)


def _refuse_constant(constant: str) -> None:
    # `json` reads NaN and Infinity, which are not JSON and which a server may refuse.
    raise ValueError(constant)


def _lower_case_names(headers: Mapping[str, str]) -> dict[str, str]:
    return {name.lower(): value for name, value in headers.items()}


def _method(body: Mapping[str, Any]) -> str:
    method = body.get("method")
    if body.get("jsonrpc") != "2.0" or not isinstance(method, str) or not method:
        raise InvalidRequestError(
            'The body must hold `jsonrpc` of "2.0" and a `method` that is text.'
        )
    return method


def _checked_params(
    headers: Mapping[str, str], method: str, params: Any
) -> Mapping[str, object]:
    version = headers.get("mcp-protocol-version")
    if version is None:
        raise HeaderMismatchError("The MCP-Protocol-Version header is missing.")
    if version != PROTOCOL_VERSION:
        raise UnsupportedProtocolVersionError(
            "Unsupported protocol version",
            data={"supported": [PROTOCOL_VERSION], "requested": version},
        )
    if headers.get("mcp-method") != method:
        raise HeaderMismatchError(
            "The Mcp-Method header is missing or differs from `method` in the body."
        )
    meta = params.get("_meta") if isinstance(params, dict) else None
    if not isinstance(meta, dict):
        raise InvalidParamsError("`params` must be an object that holds `_meta`.")
    if not isinstance(meta.get(META_PROTOCOL_VERSION), str):
        raise InvalidParamsError(f"`_meta` must hold `{META_PROTOCOL_VERSION}`.")
    if not isinstance(meta.get(META_CLIENT_CAPABILITIES), dict):
        raise InvalidParamsError(f"`_meta` must hold `{META_CLIENT_CAPABILITIES}`.")
    if meta[META_PROTOCOL_VERSION] != version:
        raise HeaderMismatchError(
            f"The MCP-Protocol-Version header differs from `{META_PROTOCOL_VERSION}`."
        )
    if method == "tools/call":
        name = params.get("name")
        if not isinstance(name, str) or not name:
            raise InvalidParamsError("`params.name` must be the name of a tool.")
        # The base64 form of the header is not read: every tool name the gateway and
        # the example servers serve is plain ASCII.
        if headers.get("mcp-name") != name:
            raise HeaderMismatchError(
                "The Mcp-Name header is missing or differs from `params.name`."
            )
    elif "," in headers.get("mcp-name", ""):
        # A header sent twice is read as its values joined with a comma. No other
        # method compares the name with the body, so it is refused here.
        raise HeaderMismatchError("The Mcp-Name header holds more than one value.")
    return params
