"""The server client behind the app: a server's own error, and rules 10 and 11."""

import dataclasses
import json
import logging

import httpx
import pytest

from mcp_gateway.create_app import create_app
from mcp_gateway.gateway_types import Server
from mcp_gateway.http_tool_server import HttpToolServer
from tests.made_up_parts import (
    A_TOOL_SCHEMA,
    KEY_OF_AGENT_FOR_ALICE,
    MadeUpGateway,
    mcp_request,
)

NOTES = Server(name="notes", url="https://notes.example/mcp", timeout_seconds=30.0)
CREDENTIAL_OF_ALICE = "notes-token-of-alice"
SERVER_REPLY = "text-only-the-server-wrote"
WITH_KNOWN_KEY = {"Authorization": f"Bearer {KEY_OF_AGENT_FOR_ALICE}"}
# The definition the made-up gateway holds as approved.
GET_NOTE = {
    "name": "get_note",
    "description": "The made-up tool get_note.",
    "inputSchema": A_TOOL_SCHEMA,
}
A_RESULT = {"resultType": "complete", "content": []}


@dataclasses.dataclass
class MadeUpNotesServer:
    """Answers a list with one approved tool, and a call as it is told."""

    call_status: int = 200
    call_error: dict[str, object] | None = None
    list_status: int = 200
    sent: list[httpx.Request] = dataclasses.field(default_factory=list)

    def answer(self, request: httpx.Request) -> httpx.Response:
        self.sent.append(request)
        body = json.loads(request.content)
        reply: dict[str, object] = {"jsonrpc": "2.0", "id": body["id"]}
        if body["method"] == "tools/list":
            reply["result"] = {"tools": [GET_NOTE]}
            return httpx.Response(self.list_status, json=reply)
        if self.call_error is None:
            reply["result"] = A_RESULT
        else:
            reply["error"] = self.call_error
        return httpx.Response(self.call_status, json=reply)


async def answer_of(
    gateway: MadeUpGateway,
    server: MadeUpNotesServer,
    headers: dict[str, str],
    raw_body: bytes,
) -> httpx.Response:
    """Send one request to the app, with the server client as its notes server."""
    http_client = httpx.AsyncClient(transport=httpx.MockTransport(server.answer))
    tool_servers = {
        **gateway.parts.tool_servers,
        "notes": HttpToolServer(NOTES, http_client),
    }
    parts = dataclasses.replace(gateway.parts, tool_servers=tool_servers)
    transport = httpx.ASGITransport(app=create_app(parts))
    async with httpx.AsyncClient(transport=transport, base_url="http://g") as client:
        return await client.post(
            "/mcp", content=raw_body, headers=headers | WITH_KNOWN_KEY
        )


A_CALL = mcp_request("tools/call", name="notes__get_note", arguments={"id": "n1"})


async def test_a_call_through_the_app_reaches_the_server_and_returns_its_result() -> None:
    server = MadeUpNotesServer()
    gateway = MadeUpGateway()

    response = await answer_of(gateway, server, *A_CALL)

    assert response.status_code == 200
    assert response.json()["result"] == A_RESULT
    assert [json.loads(request.content)["method"] for request in server.sent] == [
        "tools/list",
        "tools/call",
    ]
    assert json.loads(server.sent[1].content)["params"]["name"] == "get_note"
    assert [record.outcome for record in gateway.recorder.records] == ["allowed", "ok"]


@pytest.mark.parametrize("status_of_the_server", [200, 400])
async def test_a_servers_json_rpc_error_is_passed_on_with_its_code_and_no_text(
    status_of_the_server: int,
) -> None:
    server = MadeUpNotesServer(
        call_status=status_of_the_server,
        call_error={
            "code": -32001,
            "message": SERVER_REPLY,
            "data": {"reply": SERVER_REPLY},
        },
    )
    gateway = MadeUpGateway()

    response = await answer_of(gateway, server, *A_CALL)

    assert response.status_code == 400
    assert response.json() == {
        "jsonrpc": "2.0",
        "id": 7,
        "error": {
            "code": -32001,
            "message": "The server answered the call with an error.",
        },
    }
    assert [record.outcome for record in gateway.recorder.records] == [
        "allowed",
        "server_error",
    ]


@pytest.mark.parametrize(
    ("server", "status"),
    [
        (MadeUpNotesServer(), 200),
        (MadeUpNotesServer(call_status=401), 502),
        (MadeUpNotesServer(call_status=500), 502),
        (MadeUpNotesServer(list_status=500), 502),
        (MadeUpNotesServer(call_error={"code": -32602, "message": "told below"}), 400),
    ],
)
@pytest.mark.parametrize("method", ["tools/call", "tools/list"])
async def test_through_the_app_no_key_or_credential_crosses_to_the_other_side(
    method: str, server: MadeUpNotesServer, status: int, caplog: pytest.LogCaptureFixture
) -> None:
    # A server that repeats the credential it was sent, in an error.
    if server.call_error is not None:
        server.call_error["message"] = f"The credential {CREDENTIAL_OF_ALICE} was sent."
    server.sent.clear()
    gateway = MadeUpGateway()
    request = A_CALL if method == "tools/call" else mcp_request("tools/list")

    with caplog.at_level(logging.DEBUG):
        response = await answer_of(gateway, server, *request)

    # A list leaves a failed server out and is still answered.
    assert response.status_code == (status if method == "tools/call" else 200)
    assert CREDENTIAL_OF_ALICE not in response.text
    assert CREDENTIAL_OF_ALICE not in str(response.headers)
    assert CREDENTIAL_OF_ALICE not in caplog.text
    assert KEY_OF_AGENT_FOR_ALICE not in caplog.text
    assert server.sent
    for sent in server.sent:
        assert sent.headers["Authorization"] == f"Bearer {CREDENTIAL_OF_ALICE}"
        assert KEY_OF_AGENT_FOR_ALICE not in str(sent.headers.raw)
        assert KEY_OF_AGENT_FOR_ALICE.encode() not in sent.content
