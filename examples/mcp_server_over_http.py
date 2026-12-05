"""What both example servers share: `POST /mcp` over a few tools written in Python."""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from mcp_gateway.gateway_errors import GatewayError
from mcp_gateway.read_mcp_request import read_mcp_request

INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602
# How long a client may keep the tool list. Each server lists the same tools for
# every credential, so the list is `public`.
LIFETIME_OF_THE_TOOL_LIST_IN_MS = 60_000


class ToolCallFailedError(Exception):
    """A call the tool could not answer. Its text goes to the caller in the result."""


@dataclass(frozen=True)
class ExampleTool:
    definition: Mapping[str, object]  # as `tools/list` gives it, with `name`
    # Takes who called and the call's `arguments`, and returns the text of the result.
    answer: Callable[[str, Mapping[str, object]], str]


def create_mcp_server_app(
    who_holds: Mapping[str, str], tools: Sequence[ExampleTool]
) -> Starlette:
    """Build a server that answers `tools/list` and `tools/call` for the tools.

    `who_holds` gives who each credential belongs to. Any other credential gets 401.
    """
    tool_named = {str(tool.definition["name"]): tool for tool in tools}

    async def mcp(request: Request) -> JSONResponse:
        who = who_holds.get(_bearer_credential(request))
        if who is None:
            refusal = _error(
                401, INVALID_REQUEST, "The credential is missing or unknown."
            )
            refusal.headers["WWW-Authenticate"] = "Bearer"
            return refusal
        try:
            asked = read_mcp_request(request.headers, await request.body())
        except GatewayError as error:
            # `data` holds the versions of a wrong-version error.
            return _error(
                error.status, error.code, error.message, error.request_id, error.data
            )
        if asked.method == "tools/list":
            result: dict[str, object] = {
                "resultType": "complete",
                "tools": [tool.definition for tool in tools],
                "ttlMs": LIFETIME_OF_THE_TOOL_LIST_IN_MS,
                "cacheScope": "public",
            }
        elif asked.method == "tools/call":
            tool = tool_named.get(str(asked.params["name"]))
            if tool is None:
                return _error(400, INVALID_PARAMS, "Unknown tool.", asked.id)
            result = _result_of_a_call(tool, who, asked.params.get("arguments", {}))
        else:
            return _error(404, METHOD_NOT_FOUND, "Unknown method.", asked.id)
        return JSONResponse({"jsonrpc": "2.0", "id": asked.id, "result": result})

    return Starlette(routes=[Route("/mcp", mcp, methods=["POST"])])


def _bearer_credential(request: Request) -> str:
    form, _, credential = request.headers.get("Authorization", "").partition(" ")
    return credential if form.lower() == "bearer" else ""


def _result_of_a_call(
    tool: ExampleTool, who: str, arguments: object
) -> dict[str, object]:
    # A call that fails is a result with `isError`, and not a JSON-RPC error, so the
    # agent that called reads why and can call again.
    try:
        if not isinstance(arguments, dict):
            raise ToolCallFailedError("`arguments` must be an object.")
        text, failed = tool.answer(who, arguments), False
    except ToolCallFailedError as error:
        text, failed = str(error), True
    return {
        "resultType": "complete",
        "content": [{"type": "text", "text": text}],
        "isError": failed,
    }


def _error(
    status: int,
    code: int,
    message: str,
    request_id: str | int | None = None,
    data: Mapping[str, object] | None = None,
) -> JSONResponse:
    error: dict[str, object] = {"code": code, "message": message}
    if data is not None:
        error["data"] = data
    return JSONResponse(
        {"jsonrpc": "2.0", "id": request_id, "error": error}, status_code=status
    )


def text_argument(arguments: Mapping[str, object], name: str) -> str:
    """Return the argument that must be text, or fail the call."""
    value = arguments.get(name)
    if not isinstance(value, str) or not value:
        raise ToolCallFailedError(f"`{name}` must be text that is not empty.")
    return value


def credential_in(environment: Mapping[str, str], variable: str) -> str:
    """Return the credential a variable holds, or stop the start when it is not set."""
    credential = environment.get(variable)
    if not credential:
        raise RuntimeError(f"The environment variable {variable} is not set.")
    return credential
