"""The app in process: rules 22 and 26, the key's form and each errors table row."""

import asyncio
import json

import httpx
import pytest

from mcp_gateway.create_app import create_app
from mcp_gateway.gateway_errors import ServerFailedError, ServerTimeoutError
from tests.made_up_parts import (
    A_COMPLETE_RESULT,
    KEY_OF_AGENT_FOR_ALICE,
    MadeUpGateway,
    MadeUpToolServer,
    RecorderThatPausesInALastRecord,
    RecordingCallRecorder,
    RecordingRateLimiter,
    mcp_request,
)

MCP_PATH = "/mcp"
WITH_KNOWN_KEY = {"Authorization": f"Bearer {KEY_OF_AGENT_FOR_ALICE}"}
SERVER_REPLY = "text-a-server-client-put-in-its-error"
A_CALL = mcp_request("tools/call", name="notes__get_note")
A_DISCOVER = mcp_request("server/discover")
ERROR_CONTENT_TYPE = "application/json"


class TimeoutOfOneServerClient(ServerTimeoutError):
    """A server error of a server client's own kind."""


def client_of(gateway: MadeUpGateway) -> httpx.AsyncClient:
    """A client that calls the app in process, with no network."""
    transport = httpx.ASGITransport(app=create_app(gateway.parts))
    return httpx.AsyncClient(transport=transport, base_url="http://gateway")


async def answer_of(
    gateway: MadeUpGateway, headers: dict[str, str], raw_body: bytes
) -> httpx.Response:
    """Send one request to `POST /mcp` with the key of the agent for alice."""
    async with client_of(gateway) as client:
        return await client.post(
            MCP_PATH, content=raw_body, headers=headers | WITH_KNOWN_KEY
        )


def is_a_json_rpc_error(response: httpx.Response, code: int) -> bool:
    body = response.json()
    return (
        response.headers["Content-Type"] == ERROR_CONTENT_TYPE
        and set(body) == {"jsonrpc", "id", "error"}
        and body["jsonrpc"] == "2.0"
        and body["error"]["code"] == code
        and isinstance(body["error"]["message"], str)
    )


async def test_a_request_is_answered_with_one_json_rpc_response() -> None:
    gateway = MadeUpGateway()

    response = await answer_of(gateway, *mcp_request("server/discover", request_id=31))

    assert response.status_code == 200
    assert response.headers["Content-Type"] == "application/json"
    body = response.json()
    assert (body["jsonrpc"], body["id"]) == ("2.0", 31)
    assert body["result"]["supportedVersions"] == ["2026-07-28"]


async def test_a_call_reaches_its_server_with_the_callers_mcp_param_headers() -> None:
    gateway = MadeUpGateway()
    headers, raw_body = A_CALL

    response = await answer_of(
        gateway, headers | {"Mcp-Param-Region": "eu", "X-Other": "left out"}, raw_body
    )

    assert response.status_code == 200
    assert response.json()["result"] == A_COMPLETE_RESULT.body
    [call] = gateway.notes.calls
    # HTTP header names do not depend on letter case, and the app gives them lower.
    assert call.param_headers == {"mcp-param-region": "eu"}


@pytest.mark.parametrize(
    ("header", "value", "code"),
    [
        ("MCP-Protocol-Version", None, -32020),
        ("MCP-Protocol-Version", "2025-06-18", -32022),
        ("Mcp-Method", None, -32020),
        ("Mcp-Method", "tools/list", -32020),
        ("Mcp-Name", None, -32020),
        ("Mcp-Name", "notes__search_notes", -32020),
    ],
)
async def test_a_header_that_is_missing_or_disagrees_with_the_body_gets_400(
    header: str, value: str | None, code: int
) -> None:
    gateway = MadeUpGateway()
    headers, raw_body = mcp_request("tools/call", request_id=7, name="notes__get_note")
    headers = {name: sent for name, sent in headers.items() if name != header}
    if value is not None:
        headers[header] = value

    response = await answer_of(gateway, headers, raw_body)

    assert response.status_code == 400
    assert is_a_json_rpc_error(response, code)
    assert response.json()["id"] == 7
    assert gateway.notes.calls == []
    assert gateway.notes.listed_with == []
    assert [record.outcome for record in gateway.recorder.records] == ["invalid_request"]


@pytest.mark.parametrize(
    ("header", "first_value", "code"),
    [
        ("Mcp-Method", "tools/list", -32020),
        ("Mcp-Method", "tools/call", -32020),
        ("Mcp-Name", "notes__search_notes", -32020),
        ("MCP-Protocol-Version", "2025-06-18", -32022),
    ],
)
async def test_a_header_sent_twice_gets_400_and_reaches_no_server(
    header: str, first_value: str, code: int
) -> None:
    gateway = MadeUpGateway()
    headers, raw_body = mcp_request("tools/call", request_id=7, name="notes__get_note")
    # The value that agrees with the body is sent last.
    sent = [(header, first_value), *headers.items(), *WITH_KNOWN_KEY.items()]

    async with client_of(gateway) as client:
        response = await client.post(MCP_PATH, content=raw_body, headers=sent)

    assert response.status_code == 400
    assert is_a_json_rpc_error(response, code)
    assert response.json()["id"] == 7
    assert gateway.notes.calls == []
    assert gateway.notes.listed_with == []
    assert [record.outcome for record in gateway.recorder.records] == ["invalid_request"]


@pytest.mark.parametrize("method", ["tools/list", "server/discover"])
async def test_two_name_headers_get_400_on_a_request_that_is_not_a_call(
    method: str,
) -> None:
    gateway = MadeUpGateway()
    headers, raw_body = mcp_request(method, request_id=7)
    sent = [
        ("Mcp-Name", "notes__get_note"),
        ("Mcp-Name", "notes__get_note"),
        *headers.items(),
        *WITH_KNOWN_KEY.items(),
    ]

    async with client_of(gateway) as client:
        response = await client.post(MCP_PATH, content=raw_body, headers=sent)

    assert response.status_code == 400
    assert is_a_json_rpc_error(response, -32020)
    assert response.json()["id"] == 7
    assert gateway.notes.listed_with == []
    assert [record.outcome for record in gateway.recorder.records] == ["invalid_request"]


async def test_the_error_for_an_unsupported_version_names_the_supported_ones() -> None:
    headers, raw_body = A_DISCOVER

    response = await answer_of(
        MadeUpGateway(), headers | {"MCP-Protocol-Version": "2025-06-18"}, raw_body
    )

    assert response.json()["error"]["data"] == {
        "supported": ["2026-07-28"],
        "requested": "2025-06-18",
    }


def a_body_without_meta() -> bytes:
    request = {"jsonrpc": "2.0", "id": 7, "method": "server/discover", "params": {}}
    return json.dumps(request).encode()


@pytest.mark.parametrize(
    ("gateway", "headers", "raw_body", "status", "code", "request_id"),
    [
        (MadeUpGateway(), A_DISCOVER[0], b"not json", 400, -32700, None),
        (MadeUpGateway(), A_DISCOVER[0], b"[]", 400, -32600, None),
        (MadeUpGateway(), A_DISCOVER[0], a_body_without_meta(), 400, -32602, 7),
        (MadeUpGateway(), *mcp_request("resources/list"), 404, -32601, 7),
        (
            MadeUpGateway(),
            *mcp_request("tools/call", name="notes__no_such_tool"),
            400,
            -32602,
            7,
        ),
        (
            MadeUpGateway(rate_limiter=RecordingRateLimiter(allows=False)),
            *A_CALL,
            429,
            -32603,
            7,
        ),
        (
            MadeUpGateway(recorder=RecordingCallRecorder(fails=True)),
            *A_CALL,
            503,
            -32603,
            7,
        ),
        (
            MadeUpGateway(
                notes=MadeUpToolServer(fails_with=ServerTimeoutError(SERVER_REPLY))
            ),
            *A_CALL,
            504,
            -32603,
            7,
        ),
        (
            MadeUpGateway(
                notes=MadeUpToolServer(fails_with=ServerFailedError(SERVER_REPLY))
            ),
            *A_CALL,
            502,
            -32603,
            7,
        ),
        (
            MadeUpGateway(
                notes=MadeUpToolServer(
                    fails_with=TimeoutOfOneServerClient(
                        SERVER_REPLY, data={"reply": SERVER_REPLY}
                    )
                )
            ),
            *A_CALL,
            504,
            -32603,
            7,
        ),
        (
            MadeUpGateway(
                notes=MadeUpToolServer(
                    fails_with=ServerFailedError(
                        SERVER_REPLY, data={"reply": SERVER_REPLY}
                    )
                )
            ),
            *A_CALL,
            502,
            -32603,
            7,
        ),
    ],
)
async def test_each_refused_or_failed_request_gets_its_status_and_code_in_one_shape(
    gateway: MadeUpGateway,
    headers: dict[str, str],
    raw_body: bytes,
    status: int,
    code: int,
    request_id: int | None,
) -> None:
    response = await answer_of(gateway, headers, raw_body)

    assert response.status_code == status
    assert is_a_json_rpc_error(response, code)
    assert response.json()["id"] == request_id
    assert set(response.json()["error"]) == {"code", "message"}
    # A server client's own text may hold the server's reply, so it is not sent on.
    assert SERVER_REPLY not in response.text


async def test_an_error_the_gateway_did_not_expect_gets_500_and_a_fixed_message(
    caplog: pytest.LogCaptureFixture,
) -> None:
    text_of_the_error = "a-reply-or-a-key-the-error-carried"
    gateway = MadeUpGateway(
        notes=MadeUpToolServer(fails_with=RuntimeError(text_of_the_error))
    )

    response = await answer_of(gateway, *A_CALL)

    assert response.status_code == 500
    assert response.json() == {
        "jsonrpc": "2.0",
        "id": None,
        "error": {"code": -32603, "message": "The gateway failed."},
    }
    assert text_of_the_error not in response.text
    # The log line names the error's kind and leaves its text out.
    assert "RuntimeError" in caplog.text
    assert text_of_the_error not in caplog.text
    assert [record.outcome for record in gateway.recorder.records] == [
        "allowed",
        "gateway_failed",
    ]


@pytest.mark.parametrize(
    "authorization",
    [
        [],
        ["Bearer a-key-nobody-has"],
        [KEY_OF_AGENT_FOR_ALICE],
        [f"Basic {KEY_OF_AGENT_FOR_ALICE}"],
        ["Bearer"],
        [f"Bearer {KEY_OF_AGENT_FOR_ALICE} and-more"],
        [f"Bearer {KEY_OF_AGENT_FOR_ALICE}", f"Bearer {KEY_OF_AGENT_FOR_ALICE}"],
    ],
)
async def test_a_key_that_is_missing_unknown_or_not_one_bearer_key_gets_401(
    authorization: list[str],
) -> None:
    gateway = MadeUpGateway()
    headers, raw_body = A_CALL
    sent = [*headers.items(), *(("Authorization", value) for value in authorization)]

    async with client_of(gateway) as client:
        response = await client.post(MCP_PATH, content=raw_body, headers=sent)

    assert response.status_code == 401
    assert is_a_json_rpc_error(response, -32600)
    assert response.json()["id"] is None
    assert response.headers["WWW-Authenticate"] == "Bearer"
    assert gateway.rate_limiter.asked_for == []
    assert gateway.notes.calls == []
    assert gateway.recorder.records == []


@pytest.mark.parametrize("scheme", ["Bearer", "bearer", "BEARER"])
async def test_a_bearer_key_is_accepted_with_the_scheme_in_any_letter_case(
    scheme: str,
) -> None:
    headers, raw_body = A_DISCOVER
    key = {"Authorization": f"{scheme} {KEY_OF_AGENT_FOR_ALICE}"}

    async with client_of(MadeUpGateway()) as client:
        response = await client.post(MCP_PATH, content=raw_body, headers=headers | key)

    assert response.status_code == 200


async def test_healthz_answers_ok_without_a_key_and_writes_no_record() -> None:
    gateway = MadeUpGateway()

    async with client_of(gateway) as client:
        response = await client.get("/healthz")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert gateway.recorder.records == []
    assert gateway.rate_limiter.asked_for == []


@pytest.mark.parametrize(
    ("method", "path", "status", "allow"),
    [
        ("GET", "/v1/tools", 404, set()),
        # A path with a slash added is not served, and the caller is not redirected.
        ("POST", "/mcp/", 404, set()),
        ("GET", MCP_PATH, 405, {"POST"}),
        ("DELETE", MCP_PATH, 405, {"POST"}),
        ("POST", "/healthz", 405, {"GET", "HEAD"}),
    ],
)
async def test_a_path_or_method_the_gateway_does_not_serve_gets_the_error_shape(
    method: str, path: str, status: int, allow: set[str]
) -> None:
    gateway = MadeUpGateway()

    async with client_of(gateway) as client:
        response = await client.request(method, path, headers=WITH_KNOWN_KEY)

    assert response.status_code == status
    assert is_a_json_rpc_error(response, -32601)
    assert response.json()["id"] is None
    # A 405 names the methods the path takes, as HTTP asks.
    allowed = response.headers.get("Allow")
    assert set(allowed.split(", ") if allowed else []) == allow
    assert gateway.recorder.records == []


async def test_a_request_cancelled_in_its_last_record_through_the_app_keeps_it() -> None:
    recorder = RecorderThatPausesInALastRecord()
    gateway = MadeUpGateway(recorder=recorder)

    # The limit is the test's own: a wait that never ends fails the test.
    async with asyncio.timeout(5.0), client_of(gateway) as client:
        request = asyncio.create_task(
            client.post(
                MCP_PATH, content=A_DISCOVER[1], headers=A_DISCOVER[0] | WITH_KNOWN_KEY
            )
        )
        await recorder.writing.wait()
        request.cancel()
        await asyncio.sleep(0)
        still_waiting = not request.done()
        recorder.may_finish.set()
        with pytest.raises(asyncio.CancelledError):
            await request

    assert still_waiting
    assert [record.outcome for record in recorder.records] == ["ok"]
    assert recorder.writes_started == ["ok"]
