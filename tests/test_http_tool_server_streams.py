"""The server client over a made-up transport: how it reads a streamed reply."""

import json
from collections.abc import AsyncIterator

import httpx
import pytest

from mcp_gateway.gateway_errors import (
    ServerAnsweredWithErrorError,
    ServerFailedError,
)
from mcp_gateway.gateway_types import ToolCallResult, ToolList
from tests.made_up_server import (
    A_RESULT,
    CREDENTIAL,
    EVENT_STREAM,
    SERVER_REPLY,
    body_reply,
    call,
    id_of,
    result_reply,
    server_with,
)

A_NOTICE = '{"jsonrpc":"2.0","method":"notifications/progress","params":{"progress":1}}'
THE_RESPONSE = '{"jsonrpc":"2.0","id":ID,"result":' + json.dumps(A_RESULT) + "}"


@pytest.mark.parametrize(
    "stream",
    [
        f"data: {THE_RESPONSE}\n\n",
        f"data: {A_NOTICE}\n\ndata: {A_NOTICE}\n\ndata: {THE_RESPONSE}\n\n",
        # A comment line keeps the connection open, and an event may have no data.
        f": keep-alive\n\nevent: message\nid: 1\n\ndata: {THE_RESPONSE}\n\n",
        f"event: message\r\nid: 7\r\ndata:{THE_RESPONSE}\r\n\r\n",
        # A stream may start with a byte order mark.
        f"\ufeffdata: {THE_RESPONSE}\n\n",
        # A line may end with a carriage return alone.
        f"data: {THE_RESPONSE}\r\r",
        # The data of one event may be sent as several lines.
        (
            'data: {"jsonrpc":"2.0",\ndata: "id":ID,\n'
            f'data: "result":{json.dumps(A_RESULT)}}}\n\n'
        ),
        # An event with empty data is not a message.
        f"data:\n\ndata: {THE_RESPONSE}\n\n",
        # What follows the response is not read.
        f"data: {THE_RESPONSE}\n\ndata: not json\n\n",
        # A response to another request is not this request's.
        (
            'data: {"jsonrpc":"2.0","id":"another","result":{}}\n\n'
            f"data: {THE_RESPONSE}\n\n"
        ),
    ],
)
async def test_a_streamed_reply_is_read_to_the_same_result_as_a_plain_one(
    stream: str,
) -> None:
    plain = await call(server_with(result_reply(A_RESULT)))

    streamed = await call(
        server_with(body_reply(stream, "text/event-stream; charset=utf-8"))
    )

    assert streamed == plain == ToolCallResult(body=A_RESULT, kind="complete")


async def test_a_stream_that_arrives_in_pieces_cut_anywhere_is_read_the_same() -> None:
    # U+2028 is a line end to Python and not to an event stream, and JSON text may
    # hold it.
    result = {"content": [{"type": "text", "text": "one\u2028two"}]}
    message = json.dumps({"jsonrpc": "2.0", "id": "ID", "result": result})
    message = message.replace('"ID"', "ID").replace("\\u2028", "\u2028")
    # The data is sent as two lines, cut between two members of the message.
    first, rest = message.split(", ", 1)
    stream = f": a comment\r\n\r\ndata: {first},\r\ndata: {rest}\r\n\r\n"

    for cut in range(len(stream) + 1):

        def answer(request: httpx.Request, cut: int = cut) -> httpx.Response:
            text = stream.replace("ID", json.dumps(id_of(request)))
            pieces = [text[:cut].encode(), text[cut:].encode()]
            return httpx.Response(200, headers=EVENT_STREAM, stream=_Pieces(pieces))

        assert (await call(server_with(answer))).body == result


class _Pieces(httpx.AsyncByteStream):
    def __init__(self, pieces: list[bytes]) -> None:
        self.pieces = pieces

    async def __aiter__(self) -> AsyncIterator[bytes]:
        for piece in self.pieces:
            yield piece


async def test_a_streamed_list_is_read_like_a_plain_one() -> None:
    result = '{"tools":[],"ttlMs":1000,"cacheScope":"private"}'
    stream = f'data: {{"jsonrpc":"2.0","id":ID,"result":{result}}}\n\n'

    tool_list = await server_with(body_reply(stream, "text/event-stream")).list_tools(
        CREDENTIAL
    )

    assert tool_list == ToolList((), seconds_to_live=1.0, same_for_every_caller=False)


@pytest.mark.parametrize(
    "stream",
    [
        "",
        f"data: {A_NOTICE}\n\n",
        f": {SERVER_REPLY}\n\n",
        f"data: {SERVER_REPLY}\n\n",
        # An event ends with an empty line, so this one was cut off.
        f"data: {THE_RESPONSE}\n",
    ],
)
async def test_a_stream_that_ends_with_no_response_is_a_failed_server(
    stream: str,
) -> None:
    with pytest.raises(ServerFailedError) as raised:
        await call(server_with(body_reply(stream, "text/event-stream")))

    assert SERVER_REPLY not in raised.value.message


async def test_a_json_rpc_error_in_a_stream_is_raised_like_a_plain_one() -> None:
    stream = 'data: {"jsonrpc":"2.0","id":ID,"error":{"code":-32001,"message":"m"}}\n\n'

    with pytest.raises(ServerAnsweredWithErrorError) as raised:
        await call(server_with(body_reply(stream, "text/event-stream")))

    assert raised.value.code == -32001
