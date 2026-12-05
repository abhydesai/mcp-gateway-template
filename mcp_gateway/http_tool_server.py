"""The client for one MCP server that speaks revision 2026-07-28 over Streamable HTTP."""

import json
import re
import uuid
from collections.abc import AsyncIterator, Mapping
from dataclasses import dataclass
from typing import Any, Literal

import httpx

from mcp_gateway.gateway_errors import (
    ServerAnsweredWithErrorError,
    ServerFailedError,
    ServerTimeoutError,
)
from mcp_gateway.gateway_types import Server, Tool, ToolCallResult, ToolList
from mcp_gateway.read_mcp_request import (
    META_CLIENT_CAPABILITIES,
    META_PROTOCOL_VERSION,
    PROTOCOL_VERSION,
)

# Whatever its body holds, a reply with one of these, or with a 5xx, is a failed server.
STATUSES_OF_A_FAILED_SERVER = (401, 403, 429)
SCOPES_OF_A_LIST = ("public", "private")
BYTE_ORDER_MARK = "\ufeff"
# What the gateway sends as `_meta` on a request of its own. A call carries the
# caller's `_meta`.
META_OF_THE_GATEWAY: Mapping[str, object] = {
    META_PROTOCOL_VERSION: PROTOCOL_VERSION,
    META_CLIENT_CAPABILITIES: {},
}
# A line of an event stream ends with one of these and with nothing else. A `\r` at
# the end of what has arrived is kept back, since a `\n` may follow it.
#
# Left out on purpose: a server that ends its lines with `\r` alone and keeps the
# stream open after the response. The last `\r` is held until more arrives, so the
# response is read when the stream ends or not at all, and the time limit ends the
# request.
END_OF_A_STREAM_LINE = re.compile(r"\r\n|\n|\r(?!\Z)")


@dataclass(frozen=True)
class HttpToolServer:
    """Sends each list page and each call to one server as one POST and reads the reply.

    No error it raises carries the server's reply, the credential or the httpx error,
    so none of them can reach a caller or a log.

    Not handled: retries, a limit on the size of a reply, a tool name that is not
    plain ASCII, and a list whose pages never end. The request handler's time limit
    ends such a list.
    """

    server: Server
    http_client: httpx.AsyncClient

    @property
    def timeout_seconds(self) -> float:
        """Return the time limit of the server's entry in the settings."""
        return self.server.timeout_seconds

    async def list_tools(self, credential: str | None) -> ToolList:
        """Return every tool the server lists for the credential, all pages read."""
        tools: list[Tool] = []
        lifetimes: list[float] = []
        same_for_every_caller = True
        params: dict[str, object] = {"_meta": META_OF_THE_GATEWAY}
        while True:
            try:
                page = await self._result_of("tools/list", params, {}, credential)
            except ServerAnsweredWithErrorError:
                # Only the error of a call is passed on: the caller did not send
                # this request.
                raise ServerFailedError(
                    "The server answered the list with an error."
                ) from None
            if page.get("resultType", "complete") != "complete":
                raise _unreadable()
            tools.extend(_tools_of(page))
            seconds_to_live = _seconds_to_live(page)
            # A page with no lifetime, or with no scope the gateway knows, is not
            # kept and is for this caller only.
            says_both = "ttlMs" in page and page.get("cacheScope") in SCOPES_OF_A_LIST
            lifetimes.append(seconds_to_live if says_both else 0.0)
            same_for_every_caller &= says_both and page["cacheScope"] == "public"
            cursor = page.get("nextCursor")
            if cursor is None:
                # The list lives as long as its page with the shortest lifetime.
                # Left out on purpose: the time the later pages took. The lifetime
                # counts from the end of the read, so a page can be kept longer than
                # its server said, by one time limit of the server at most.
                return ToolList(tuple(tools), min(lifetimes), same_for_every_caller)
            if not isinstance(cursor, str):
                raise _unreadable()
            params = {"_meta": META_OF_THE_GATEWAY, "cursor": cursor}

    async def call_tool(
        self,
        tool_name: str,
        params: Mapping[str, object],
        param_headers: Mapping[str, str],
        credential: str | None,
    ) -> ToolCallResult:
        """Send one call and return its result, or raise the server's error."""
        headers = {**param_headers, "Mcp-Name": tool_name}
        result = await self._result_of("tools/call", params, headers, credential)
        return ToolCallResult(body=result, kind=_kind_of(result))

    async def _result_of(
        self,
        method: str,
        params: Mapping[str, object],
        headers: Mapping[str, str],
        credential: str | None,
    ) -> dict[str, Any]:
        """Send one request and return the `result` of the response to it."""
        request_id = uuid.uuid4().hex
        headers = {
            **headers,
            "Accept": "application/json, text/event-stream",
            "MCP-Protocol-Version": PROTOCOL_VERSION,
            "Mcp-Method": method,
        }
        if credential is not None:
            headers["Authorization"] = f"Bearer {credential}"
        body = {"jsonrpc": "2.0", "id": request_id, "method": method, "params": params}
        try:
            # httpx applies its limit to each wait on the server and not to the whole
            # request, which the request handler limits. A redirect is not followed,
            # so the credential goes to the URL in the settings and nowhere else.
            async with self.http_client.stream(
                "POST",
                self.server.url,
                headers=headers,
                json=body,
                timeout=self.server.timeout_seconds,
                follow_redirects=False,
            ) as response:
                status = response.status_code
                if status in STATUSES_OF_A_FAILED_SERVER or status >= 500:
                    raise ServerFailedError(f"The server answered {status}.")
                async for message in _messages_in(response):
                    if _is_the_response(message, request_id):
                        # The rest of a stream is not read.
                        return _result_in(message)
        except httpx.TimeoutException:
            raise ServerTimeoutError("The server did not answer in time.") from None
        except httpx.HTTPError:
            raise ServerFailedError("The request to the server failed.") from None
        if status == 200:
            raise ServerFailedError("The server's reply held no response.")
        raise ServerFailedError(f"The server answered {status} with no response.")


async def _messages_in(response: httpx.Response) -> AsyncIterator[Any]:
    """Yield the one JSON-RPC message of a plain reply, or each one of a stream."""
    content_type = response.headers.get("Content-Type", "")
    kind = content_type.partition(";")[0].strip().lower()
    if kind == "application/json":
        yield _read_json(await response.aread())
    elif kind == "text/event-stream":
        async for data in _data_of_each_event(_lines_in(response.aiter_text())):
            yield _read_json(data)


async def _lines_in(pieces: AsyncIterator[str]) -> AsyncIterator[str]:
    """Yield each line of a stream that arrives in pieces cut anywhere."""
    # Not `aiter_lines`, which also ends a line at characters JSON text may hold.
    arrived = ""
    at_the_start = True
    async for piece in pieces:
        if at_the_start and piece:
            # The event stream format lets a stream start with one byte order mark.
            piece = piece.removeprefix(BYTE_ORDER_MARK)
            at_the_start = False
        *lines, arrived = END_OF_A_STREAM_LINE.split(arrived + piece)
        for line in lines:
            yield line
    if arrived.endswith("\r"):
        yield arrived[:-1]


async def _data_of_each_event(lines: AsyncIterator[str]) -> AsyncIterator[str]:
    """Yield the data of each event of a stream that has any."""
    data: list[str] = []
    async for line in lines:
        if line:
            # A comment has no field name. Fields other than `data` are not needed.
            field, _, value = line.partition(":")
            if field == "data":
                data.append(value.removeprefix(" "))
            continue
        # An empty line ends an event. One that is cut off by the end of the stream
        # is dropped, as the event stream format says.
        if any(data):
            yield "\n".join(data)
        data = []


def _read_json(text: bytes | str) -> Any:
    try:
        return json.loads(text, parse_constant=_refuse_constant)
    # A reply nested very deep ends in RecursionError and not in a JSON error.
    except (ValueError, RecursionError):
        raise _unreadable() from None


def _refuse_constant(constant: str) -> None:
    # `json` reads NaN and Infinity, which are not JSON. The gateway could not write
    # a result that holds one into its own answer.
    raise ValueError(constant)


def _is_the_response(message: Any, request_id: str) -> bool:
    """Say whether a message is the response to the request, and not a notice."""
    # Left out on purpose: a response whose `jsonrpc` member is missing or is not
    # "2.0". It is read like any other response.
    if not isinstance(message, dict) or "method" in message:
        return False
    if "error" in message and message.get("id") is None:
        # A server that could not read the request's id answers with none.
        return True
    return message.get("id") == request_id and ("result" in message or "error" in message)


def _result_in(response: Mapping[str, Any]) -> dict[str, Any]:
    """Return the result of a response, or raise for its JSON-RPC error."""
    if "error" in response:
        error = response["error"]
        code = error.get("code") if isinstance(error, dict) else None
        # `type` and not `isinstance`, because True and False are instances of int.
        if type(code) is not int:
            raise _unreadable()
        # Only the code is kept. The message and the data are the server's own text.
        raise ServerAnsweredWithErrorError(code)
    result = response["result"]
    if not isinstance(result, dict):
        raise _unreadable()
    return result


def _tools_of(page: Mapping[str, Any]) -> list[Tool]:
    tools = page.get("tools")
    if not isinstance(tools, list):
        raise _unreadable()
    for tool in tools:
        name = tool.get("name") if isinstance(tool, dict) else None
        if not isinstance(name, str) or not name:
            raise _unreadable()
    return [Tool(name=tool["name"], definition=tool) for tool in tools]


def _seconds_to_live(page: Mapping[str, Any]) -> float:
    # A missing lifetime counts as 0, and so does a negative one.
    milliseconds = page.get("ttlMs", 0)
    if type(milliseconds) is not int:
        raise _unreadable()
    return max(milliseconds, 0) / 1000


def _kind_of(
    result: Mapping[str, Any],
) -> Literal["complete", "tool_error", "input_required"]:
    # A result with no `resultType` counts as complete, and one with a type the
    # gateway does not know is not valid.
    result_type = result.get("resultType", "complete")
    if result_type == "input_required":
        return "input_required"
    if result_type != "complete":
        raise _unreadable()
    return "tool_error" if result.get("isError") is True else "complete"


def _unreadable() -> ServerFailedError:
    return ServerFailedError("The server's reply could not be read.")
