"""The server client over a made-up transport: its requests, results and failures."""

import json
from collections.abc import Callable, Mapping

import httpx
import pytest

from mcp_gateway.gateway_errors import (
    GatewayError,
    ServerAnsweredWithErrorError,
    ServerFailedError,
    ServerTimeoutError,
)
from mcp_gateway.gateway_types import Tool, ToolList
from tests.made_up_server import (
    A_RESULT,
    CALL_PARAMS,
    CREDENTIAL,
    GET_NOTE,
    META,
    NOTES,
    SEARCH_NOTES,
    SERVER_REPLY,
    Answer,
    body_reply,
    call,
    error_reply,
    result_reply,
    server_with,
)


def test_the_time_limit_is_the_one_of_the_servers_settings_entry() -> None:
    assert server_with(result_reply({})).timeout_seconds == 12.5


async def test_a_list_is_one_post_with_the_mcp_headers_and_the_credential() -> None:
    sent: list[httpx.Request] = []

    await server_with(result_reply({"tools": []}), sent).list_tools(CREDENTIAL)

    [request] = sent
    assert (request.method, str(request.url)) == ("POST", NOTES.url)
    assert request.headers["Authorization"] == f"Bearer {CREDENTIAL}"
    assert request.headers["Accept"] == "application/json, text/event-stream"
    assert request.headers["Content-Type"] == "application/json"
    assert request.headers["MCP-Protocol-Version"] == "2026-07-28"
    assert request.headers["Mcp-Method"] == "tools/list"
    assert "Mcp-Name" not in request.headers
    body = json.loads(request.content)
    assert isinstance(body.pop("id"), str | int)
    assert body == {"jsonrpc": "2.0", "method": "tools/list", "params": {"_meta": META}}


async def test_a_call_is_one_post_with_the_tools_name_params_and_headers() -> None:
    sent: list[httpx.Request] = []
    server = server_with(result_reply(A_RESULT), sent)

    await server.call_tool(
        "get_note", CALL_PARAMS, {"mcp-param-region": "eu"}, CREDENTIAL
    )

    [request] = sent
    assert (request.method, str(request.url)) == ("POST", NOTES.url)
    assert request.headers["Authorization"] == f"Bearer {CREDENTIAL}"
    assert request.headers["MCP-Protocol-Version"] == "2026-07-28"
    assert request.headers["Mcp-Method"] == "tools/call"
    assert request.headers["Mcp-Name"] == "get_note"
    assert request.headers["Mcp-Param-Region"] == "eu"
    body = json.loads(request.content)
    assert isinstance(body.pop("id"), str | int)
    assert body == {"jsonrpc": "2.0", "method": "tools/call", "params": CALL_PARAMS}


async def test_without_a_credential_no_authorization_header_is_sent() -> None:
    sent: list[httpx.Request] = []
    server = server_with(result_reply(A_RESULT | {"tools": []}), sent)

    await server.list_tools(None)
    await server.call_tool("get_note", CALL_PARAMS, {}, None)

    assert ["Authorization" in request.headers for request in sent] == [False, False]


async def test_a_list_is_read_into_its_tools_its_lifetime_and_who_it_is_for() -> None:
    result = {
        "resultType": "complete",
        "tools": [GET_NOTE, SEARCH_NOTES],
        "ttlMs": 30_000,
        "cacheScope": "public",
    }

    tool_list = await server_with(result_reply(result)).list_tools(CREDENTIAL)

    assert tool_list == ToolList(
        tools=(Tool("get_note", GET_NOTE), Tool("search_notes", SEARCH_NOTES)),
        seconds_to_live=30.0,
        same_for_every_caller=True,
    )


@pytest.mark.parametrize(
    ("fields", "seconds_to_live", "same_for_every_caller"),
    [
        ({}, 0.0, False),
        # Each of the two fields missing on its own.
        ({"ttlMs": 1500}, 0.0, False),
        ({"cacheScope": "public"}, 0.0, False),
        ({"ttlMs": 1500, "cacheScope": "a scope the gateway does not know"}, 0.0, False),
        # A negative lifetime counts as 0.
        ({"ttlMs": -5, "cacheScope": "private"}, 0.0, False),
        ({"ttlMs": -5, "cacheScope": "public"}, 0.0, True),
        ({"ttlMs": 1500, "cacheScope": "private"}, 1.5, False),
    ],
)
async def test_a_list_with_no_lifetime_or_no_scope_is_not_kept_and_for_one_caller(
    fields: dict[str, object], seconds_to_live: float, same_for_every_caller: bool
) -> None:
    result = {"tools": [GET_NOTE]} | fields

    tool_list = await server_with(result_reply(result)).list_tools(CREDENTIAL)

    assert tool_list.seconds_to_live == seconds_to_live
    assert tool_list.same_for_every_caller is same_for_every_caller


async def test_the_pages_of_a_list_are_followed_to_the_end_as_one_list() -> None:
    sent: list[httpx.Request] = []
    # An empty cursor is still a cursor. Only a missing one ends the list.
    pages = {
        None: {"tools": [GET_NOTE], "nextCursor": "", "ttlMs": 60_000},
        "": {"tools": [], "nextCursor": "page-3", "ttlMs": 20_000},
        "page-3": {"tools": [SEARCH_NOTES], "ttlMs": 40_000},
    }

    def answer(request: httpx.Request) -> httpx.Response:
        params = json.loads(request.content)["params"]
        page = pages[params.get("cursor")] | {"cacheScope": "public"}
        return result_reply(page)(request)

    tool_list = await server_with(answer, sent).list_tools(CREDENTIAL)

    assert [tool.name for tool in tool_list.tools] == ["get_note", "search_notes"]
    # The whole list lives as long as its page with the shortest lifetime.
    assert (tool_list.seconds_to_live, tool_list.same_for_every_caller) == (20.0, True)
    assert [json.loads(request.content)["params"] for request in sent] == [
        {"_meta": META},
        {"_meta": META, "cursor": ""},
        {"_meta": META, "cursor": "page-3"},
    ]
    assert all(r.headers["Authorization"] == f"Bearer {CREDENTIAL}" for r in sent)


def two_pages(first: Mapping[str, object], second: Mapping[str, object]) -> Answer:
    """Answer a list with a page of one tool, then with a last page of another."""

    def answer(request: httpx.Request) -> httpx.Response:
        is_first = "cursor" not in json.loads(request.content)["params"]
        page = (
            {"tools": [GET_NOTE], "nextCursor": "next", **first}
            if is_first
            else {"tools": [SEARCH_NOTES], **second}
        )
        return result_reply(page)(request)

    return answer


async def test_a_list_with_one_page_for_one_caller_is_for_one_caller() -> None:
    public, private = {"cacheScope": "public"}, {"cacheScope": "private"}
    lifetime = {"ttlMs": 30_000}

    tool_list = await server_with(
        two_pages(lifetime | public, lifetime | private)
    ).list_tools(CREDENTIAL)

    assert (tool_list.seconds_to_live, tool_list.same_for_every_caller) == (30.0, False)


@pytest.mark.parametrize("lacking", ["ttlMs", "cacheScope"])
@pytest.mark.parametrize("page_that_lacks_it", ["first", "second"])
async def test_a_list_with_one_page_that_lacks_a_field_is_not_kept(
    lacking: str, page_that_lacks_it: str
) -> None:
    whole = {"ttlMs": 30_000, "cacheScope": "public"}
    lacks_it = {name: value for name, value in whole.items() if name != lacking}
    pages = (lacks_it, whole) if page_that_lacks_it == "first" else (whole, lacks_it)

    tool_list = await server_with(two_pages(*pages)).list_tools(CREDENTIAL)

    assert [tool.name for tool in tool_list.tools] == ["get_note", "search_notes"]
    assert (tool_list.seconds_to_live, tool_list.same_for_every_caller) == (0.0, False)


@pytest.mark.parametrize(
    ("result", "kind"),
    [
        (A_RESULT, "complete"),
        # A result with no `resultType` counts as complete.
        ({"content": []}, "complete"),
        ({"resultType": "complete", "content": [], "isError": False}, "complete"),
        ({"resultType": "complete", "content": [], "isError": True}, "tool_error"),
        ({"resultType": "input_required", "requestState": "s"}, "input_required"),
    ],
)
async def test_a_calls_result_is_returned_as_it_came_with_its_kind(
    result: dict[str, object], kind: str
) -> None:
    called = await call(server_with(result_reply(result)))

    assert (called.body, called.kind) == (result, kind)


@pytest.mark.parametrize("status", [401, 403, 429, 500, 503])
@pytest.mark.parametrize("reply", [error_reply, result_reply])
async def test_a_status_that_means_the_server_failed_raises_server_failed(
    reply: Callable[..., Answer], status: int
) -> None:
    # Whatever the body holds, also a JSON-RPC error or a result.
    server = server_with(reply(-32602 if reply is error_reply else A_RESULT, status))

    with pytest.raises(ServerFailedError) as raised:
        await call(server)

    assert type(raised.value) is ServerFailedError
    assert SERVER_REPLY not in raised.value.message
    assert CREDENTIAL not in raised.value.message


@pytest.mark.parametrize("status", [202, 302, 307, 404, 418])
async def test_a_reply_that_is_no_json_rpc_message_names_only_its_status(
    status: int,
) -> None:
    sent: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            status, text=SERVER_REPLY, headers={"Location": "https://other.example/mcp"}
        )

    with pytest.raises(ServerFailedError) as raised:
        await call(server_with(answer, sent))

    assert str(status) in raised.value.message
    assert SERVER_REPLY not in raised.value.message
    # A redirect is not followed, so the credential goes to the server's URL only.
    assert [str(request.url) for request in sent] == [NOTES.url]


@pytest.mark.parametrize(
    ("failure", "error_kind"),
    [
        (httpx.ReadTimeout, ServerTimeoutError),
        (httpx.ConnectTimeout, ServerTimeoutError),
        (httpx.ConnectError, ServerFailedError),
        (httpx.RemoteProtocolError, ServerFailedError),
    ],
)
async def test_a_request_that_times_out_or_cannot_connect_raises_its_error(
    failure: type[httpx.TransportError], error_kind: type[GatewayError]
) -> None:
    sent: list[httpx.Request] = []

    def fail(request: httpx.Request) -> httpx.Response:
        raise failure(f"{SERVER_REPLY} {CREDENTIAL}", request=request)

    server = server_with(fail, sent)
    with pytest.raises(error_kind) as raised:
        await call(server)
    with pytest.raises(error_kind):
        await server.list_tools(CREDENTIAL)

    assert type(raised.value) is error_kind
    assert SERVER_REPLY not in raised.value.message
    assert CREDENTIAL not in raised.value.message
    # Each is sent once, with no retry.
    assert len(sent) == 2


async def test_each_request_carries_the_servers_time_limit_for_httpx() -> None:
    sent: list[httpx.Request] = []

    await call(server_with(result_reply(A_RESULT), sent))

    assert set(sent[0].extensions["timeout"].values()) == {12.5}


@pytest.mark.parametrize(
    "answer",
    [
        body_reply(b"not json"),
        body_reply(b"\xff\xfe"),
        body_reply("[]"),
        body_reply('{"jsonrpc":"2.0","id":ID}'),
        body_reply('{"jsonrpc":"2.0","id":ID,"result":[]}'),
        body_reply('{"jsonrpc":"2.0","id":ID,"result":null}'),
        body_reply('{"jsonrpc":"2.0","id":"another","result":{}}'),
        body_reply('{"jsonrpc":"2.0","result":{}}'),
        # NaN is not JSON, and the gateway could not send it on.
        body_reply('{"jsonrpc":"2.0","id":ID,"result":{"content":NaN}}'),
        body_reply('{"jsonrpc":"2.0","id":ID,"result":{}}', "text/html"),
        result_reply({"resultType": "a kind the gateway does not know"}),
        result_reply({"resultType": None}),
        error_reply("-32602"),
        error_reply(True),
        error_reply(None),
        body_reply('{"jsonrpc":"2.0","id":ID,"error":"failed"}'),
    ],
)
async def test_a_reply_to_a_call_that_cannot_be_read_is_a_failed_server(
    answer: Answer,
) -> None:
    with pytest.raises(ServerFailedError) as raised:
        await call(server_with(answer))

    assert type(raised.value) is ServerFailedError
    assert SERVER_REPLY not in raised.value.message


@pytest.mark.parametrize(
    "result",
    [
        {},
        {"tools": None},
        {"tools": {"get_note": GET_NOTE}},
        {"tools": ["get_note"]},
        {"tools": [{"description": SERVER_REPLY}]},
        {"tools": [{"name": ""}]},
        {"tools": [{"name": 7}]},
        {"tools": [], "nextCursor": 2},
        {"tools": [], "ttlMs": "5"},
        {"tools": [], "ttlMs": True},
        {"tools": [], "resultType": "input_required"},
    ],
)
async def test_a_list_that_cannot_be_read_is_a_failed_server(
    result: dict[str, object],
) -> None:
    with pytest.raises(ServerFailedError) as raised:
        await server_with(result_reply(result)).list_tools(CREDENTIAL)

    assert SERVER_REPLY not in raised.value.message


@pytest.mark.parametrize("status", [200, 400, 404])
@pytest.mark.parametrize("with_the_id", [True, False])
async def test_a_json_rpc_error_for_a_call_is_raised_with_the_servers_code_only(
    status: int, with_the_id: bool
) -> None:
    server = server_with(error_reply(-32602, status, with_the_id))

    with pytest.raises(ServerAnsweredWithErrorError) as raised:
        await call(server)

    assert raised.value.code == -32602
    assert raised.value.data is None
    assert SERVER_REPLY not in raised.value.message


async def test_a_json_rpc_error_for_a_list_is_a_failed_server() -> None:
    # The caller asked the gateway for a call or for its own list, not for this read.
    with pytest.raises(ServerFailedError) as raised:
        await server_with(error_reply(-32602, 400)).list_tools(CREDENTIAL)

    assert type(raised.value) is ServerFailedError
    assert SERVER_REPLY not in raised.value.message
