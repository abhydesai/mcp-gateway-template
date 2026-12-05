"""Tests for reading an MCP request: rule 22 on the function, and each refused body."""

import json
from typing import Any

import pytest

from mcp_gateway.gateway_errors import (
    GatewayError,
    HeaderMismatchError,
    InvalidJsonError,
    InvalidParamsError,
    InvalidRequestError,
    UnsupportedProtocolVersionError,
)
from mcp_gateway.read_mcp_request import McpRequest, read_mcp_request

META = {
    "io.modelcontextprotocol/protocolVersion": "2026-07-28",
    "io.modelcontextprotocol/clientCapabilities": {},
}


def tool_call_body() -> dict[str, Any]:
    return {
        "jsonrpc": "2.0",
        "id": 7,
        "method": "tools/call",
        "params": {
            "name": "notes__search_notes",
            "arguments": {"query": "rota"},
            "_meta": dict(META),
        },
    }


def tool_call_headers() -> dict[str, str]:
    return {
        "MCP-Protocol-Version": "2026-07-28",
        "Mcp-Method": "tools/call",
        "Mcp-Name": "notes__search_notes",
    }


def as_bytes(body: object) -> bytes:
    return json.dumps(body).encode()


def test_a_tool_call_is_read_with_its_id_its_method_and_its_params_as_sent() -> None:
    body = tool_call_body()

    request = read_mcp_request(tool_call_headers(), as_bytes(body))

    assert request == McpRequest(id=7, method="tools/call", params=body["params"])


@pytest.mark.parametrize("method", ["tools/list", "server/discover", "resources/list"])
def test_a_method_other_than_a_tool_call_is_read_without_a_name_header(
    method: str,
) -> None:
    body = {"jsonrpc": "2.0", "id": "a", "method": method, "params": {"_meta": META}}
    headers = {"MCP-Protocol-Version": "2026-07-28", "Mcp-Method": method}

    request = read_mcp_request(headers, as_bytes(body))

    assert (request.id, request.method) == ("a", method)


def test_header_names_are_matched_in_any_case() -> None:
    headers = {name.upper(): value for name, value in tool_call_headers().items()}

    request = read_mcp_request(headers, as_bytes(tool_call_body()))

    assert request.method == "tools/call"


@pytest.mark.parametrize(
    "raw_body",
    [
        b"",
        b'{"jsonrpc": "2.0", ',
        b"\xff\xfe\xfd",
        b'{"jsonrpc": "2.0", "id": NaN, "method": "tools/list"}',
        b"[" * 100_000,
    ],
)
def test_a_body_that_is_not_json_is_refused_as_a_parse_error(raw_body: bytes) -> None:
    with pytest.raises(InvalidJsonError) as refused:
        read_mcp_request(tool_call_headers(), raw_body)

    assert (refused.value.status, refused.value.code) == (400, -32700)
    assert refused.value.request_id is None


@pytest.mark.parametrize(
    "change",
    [
        {"jsonrpc": None},
        {"jsonrpc": "1.0"},
        {"method": None},
        {"method": 7},
        {"method": ""},
        {"id": None},
        {"id": True},
        {"id": 1.5},
        {"id": ["7"]},
    ],
)
def test_a_body_that_is_not_one_json_rpc_request_is_refused(
    change: dict[str, object],
) -> None:
    body = tool_call_body() | change
    for field, value in change.items():
        if value is None:
            del body[field]

    with pytest.raises(InvalidRequestError) as refused:
        read_mcp_request(tool_call_headers(), as_bytes(body))

    assert (refused.value.status, refused.value.code) == (400, -32600)


@pytest.mark.parametrize("body", [[tool_call_body()], "tools/call", 7, None])
def test_a_body_that_is_not_an_object_is_refused_also_a_batch(body: object) -> None:
    with pytest.raises(InvalidRequestError):
        read_mcp_request(tool_call_headers(), as_bytes(body))


@pytest.mark.parametrize(
    "params",
    [
        None,
        ["notes__search_notes"],
        {"name": "notes__search_notes"},
        {"name": "notes__search_notes", "_meta": "2026-07-28"},
        {
            "name": "notes__search_notes",
            "_meta": {"io.modelcontextprotocol/protocolVersion": "2026-07-28"},
        },
        {
            "name": "notes__search_notes",
            "_meta": {"io.modelcontextprotocol/clientCapabilities": {}},
        },
        {
            "name": "notes__search_notes",
            "_meta": META | {"io.modelcontextprotocol/clientCapabilities": []},
        },
        {"_meta": META},
        {"name": 7, "_meta": META},
        {"name": "", "_meta": META},
    ],
)
def test_params_without_the_meta_fields_or_a_tool_name_are_refused(
    params: object,
) -> None:
    body = tool_call_body() | {"params": params}
    if params is None:
        del body["params"]

    with pytest.raises(InvalidParamsError) as refused:
        read_mcp_request(tool_call_headers(), as_bytes(body))

    assert (refused.value.status, refused.value.code) == (400, -32602)


@pytest.mark.parametrize(
    ("header", "value"),
    [
        ("MCP-Protocol-Version", None),
        ("Mcp-Method", None),
        ("Mcp-Method", "tools/list"),
        ("Mcp-Method", "Tools/Call"),
        ("Mcp-Name", None),
        ("Mcp-Name", "notes__get_note"),
        ("Mcp-Name", "NOTES__SEARCH_NOTES"),
    ],
)
def test_a_header_that_is_missing_or_disagrees_with_the_body_is_refused(
    header: str, value: str | None
) -> None:
    headers = tool_call_headers()
    if value is None:
        del headers[header]
    else:
        headers[header] = value

    with pytest.raises(HeaderMismatchError) as refused:
        read_mcp_request(headers, as_bytes(tool_call_body()))

    assert (refused.value.status, refused.value.code) == (400, -32020)
    assert header in refused.value.message


def test_a_version_in_the_body_that_differs_from_the_header_is_refused() -> None:
    body = tool_call_body()
    body["params"]["_meta"]["io.modelcontextprotocol/protocolVersion"] = "2025-11-25"

    with pytest.raises(HeaderMismatchError):
        read_mcp_request(tool_call_headers(), as_bytes(body))


def test_an_unsupported_version_is_refused_with_the_supported_one_named() -> None:
    headers = tool_call_headers() | {"MCP-Protocol-Version": "2025-11-25"}

    with pytest.raises(UnsupportedProtocolVersionError) as refused:
        read_mcp_request(headers, as_bytes(tool_call_body()))

    assert (refused.value.status, refused.value.code) == (400, -32022)
    assert refused.value.data == {"supported": ["2026-07-28"], "requested": "2025-11-25"}


def test_a_refusal_holds_the_id_of_the_request_when_the_body_gave_one() -> None:
    with pytest.raises(GatewayError) as refused:
        read_mcp_request({}, as_bytes(tool_call_body()))

    assert refused.value.request_id == 7


def test_a_refusal_holds_no_id_when_the_body_gave_none_that_can_be_used() -> None:
    with pytest.raises(GatewayError) as refused:
        read_mcp_request(tool_call_headers(), as_bytes(tool_call_body() | {"id": True}))

    assert refused.value.request_id is None
