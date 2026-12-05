"""A made-up MCP server behind the server client, for the tests of the client."""

import json
from collections.abc import Callable

import httpx

from mcp_gateway.gateway_types import Server, ToolCallResult
from mcp_gateway.http_tool_server import HttpToolServer

NOTES = Server(name="notes", url="https://notes.example/mcp", timeout_seconds=12.5)
CREDENTIAL = "the-credential-of-the-caller"
SERVER_REPLY = "text-only-the-server-wrote"
META = {
    "io.modelcontextprotocol/protocolVersion": "2026-07-28",
    "io.modelcontextprotocol/clientCapabilities": {},
}
GET_NOTE = {"name": "get_note", "description": "Get one note.", "inputSchema": {}}
SEARCH_NOTES = {"name": "search_notes", "inputSchema": {"type": "object"}}
CALL_PARAMS = {"name": "get_note", "arguments": {"id": "n1"}, "_meta": META}
A_RESULT = {"resultType": "complete", "content": [{"type": "text", "text": "a note"}]}
EVENT_STREAM = {"Content-Type": "text/event-stream"}

Answer = Callable[[httpx.Request], httpx.Response]


def server_with(
    answer: Answer, sent: list[httpx.Request] | None = None
) -> HttpToolServer:
    """The client over a transport that answers each request with `answer`."""

    def note_and_answer(request: httpx.Request) -> httpx.Response:
        if sent is not None:
            sent.append(request)
        return answer(request)

    transport = httpx.MockTransport(note_and_answer)
    # A client that follows redirects, to show that the server client does not.
    http_client = httpx.AsyncClient(transport=transport, follow_redirects=True)
    return HttpToolServer(server=NOTES, http_client=http_client)


def id_of(request: httpx.Request) -> object:
    return json.loads(request.content)["id"]


def result_reply(result: object, status: int = 200) -> Answer:
    """Answer with the result as plain JSON, under the id of the request."""
    return lambda request: httpx.Response(
        status, json={"jsonrpc": "2.0", "id": id_of(request), "result": result}
    )


def error_reply(code: object, status: int = 200, with_the_id: bool = True) -> Answer:
    error = {"code": code, "message": SERVER_REPLY, "data": {"reply": SERVER_REPLY}}
    return lambda request: httpx.Response(
        status,
        json={
            "jsonrpc": "2.0",
            "id": id_of(request) if with_the_id else None,
            "error": error,
        },
    )


def body_reply(body: bytes | str, content_type: str = "application/json") -> Answer:
    """Answer 200 with the body as it is. `ID` in a text body becomes the request's id."""

    def answer(request: httpx.Request) -> httpx.Response:
        content = body
        if isinstance(content, str):
            content = content.replace("ID", json.dumps(id_of(request))).encode()
        return httpx.Response(
            200, content=content, headers={"Content-Type": content_type}
        )

    return answer


async def call(server: HttpToolServer) -> ToolCallResult:
    return await server.call_tool("get_note", CALL_PARAMS, {}, CREDENTIAL)
