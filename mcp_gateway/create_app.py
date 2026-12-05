"""The HTTP app: the MCP endpoint, the health endpoint and the error bodies."""

import logging
from collections.abc import Mapping

from starlette.applications import Starlette
from starlette.datastructures import Headers
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route
from starlette.types import Lifespan

from mcp_gateway.error_without_its_text import without_its_text
from mcp_gateway.gateway_errors import (
    GatewayError,
    InvalidGatewayKeyError,
    ServerFailedError,
    ServerTimeoutError,
)
from mcp_gateway.handle_mcp_request import handle_mcp_request
from mcp_gateway.swap_points import GatewayParts

logger = logging.getLogger(__name__)

# The code of a JSON-RPC error for a method that does not exist, and of one for a
# failure inside the gateway.
METHOD_NOT_FOUND = -32601
INTERNAL_ERROR = -32603

# What a caller is told for each server error. The message a server client gave its
# error is not sent, because it may hold the server's reply.
MESSAGE_OF_A_SERVER_ERROR: dict[type[GatewayError], str] = {
    ServerTimeoutError: "The server did not answer in time.",
    ServerFailedError: "The server failed.",
}

# The headers the request check compares with the body.
HEADERS_CHECKED_AGAINST_THE_BODY = ("mcp-protocol-version", "mcp-method", "mcp-name")


def create_app(
    parts: GatewayParts, lifespan: Lifespan[Starlette] | None = None
) -> Starlette:
    """Build the app that serves the gateway's two endpoints over the given parts.

    `lifespan` runs around the life of the app, for whoever built the parts to close
    what they hold.
    """

    async def mcp(request: Request) -> JSONResponse:
        # Not handled: a limit on the size of the body. The whole body is read before
        # the key is checked, so the server or proxy in front sets the limit.
        raw_body = await request.body()
        try:
            response = await handle_mcp_request(
                parts,
                _bearer_key(request.headers.getlist("Authorization")),
                _headers_for_the_request_check(request.headers),
                raw_body,
            )
        except GatewayError as error:
            return _error_response(error)
        except Exception as error:
            # An error that is not one of the gateway's own gets a fixed message, so
            # nothing the error carries reaches the caller, and the log line leaves
            # that text out too. The handler has already written the request's last
            # record.
            logger.error(
                "An MCP request ended in an error the gateway did not expect.",
                exc_info=without_its_text(error),
            )
            return _error_body(500, INTERNAL_ERROR, "The gateway failed.")
        return JSONResponse(response)

    async def healthz(request: Request) -> JSONResponse:
        return JSONResponse({"status": "ok"})

    # A path or a method the app does not serve never reaches an endpoint, so the app
    # answers it here in the same shape as every other error.
    async def not_found(request: Request, error: Exception) -> JSONResponse:
        return _error_body(404, METHOD_NOT_FOUND, "The gateway does not serve this path.")

    async def method_not_allowed(request: Request, error: Exception) -> JSONResponse:
        # The router's error carries the `Allow` header that HTTP asks for on a 405.
        return _error_body(
            405,
            METHOD_NOT_FOUND,
            "The path does not take this method.",
            headers=getattr(error, "headers", None),
        )

    app = Starlette(
        routes=[
            Route("/mcp", mcp, methods=["POST"]),
            Route("/healthz", healthz, methods=["GET"]),
        ],
        exception_handlers={404: not_found, 405: method_not_allowed},
        lifespan=lifespan,
    )
    # `/mcp/` is a path the gateway does not serve. Starlette would answer it with a
    # redirect to `/mcp`, and the errors table gives it the 404 above.
    app.router.redirect_slashes = False
    return app


def _headers_for_the_request_check(headers: Headers) -> dict[str, str]:
    """Return each header once, by its lower-case name."""
    # Any other header sent twice is read as its last value.
    read = dict(headers.items())
    for name in HEADERS_CHECKED_AGAINST_THE_BODY:
        values = headers.getlist(name)
        if len(values) > 1:
            # Joined with a comma, as HTTP reads a header that is sent twice. The
            # joined text differs from the body, so the request check refuses it and
            # a value that agrees cannot hide one that does not.
            read[name] = ", ".join(values)
    return read


def _bearer_key(authorization_headers: list[str]) -> str | None:
    """Return the key of the one `Authorization: Bearer <key>` header, or None."""
    if len(authorization_headers) != 1:
        return None
    words = authorization_headers[0].split()
    if len(words) == 2 and words[0].lower() == "bearer":
        return words[1]
    return None


def _error_response(error: GatewayError) -> JSONResponse:
    message, data = error.message, error.data
    for kind_of_server_error, fixed_message in MESSAGE_OF_A_SERVER_ERROR.items():
        # A subclass that a server client raises gets the fixed message too, and
        # nothing the client put in its error is sent.
        if isinstance(error, kind_of_server_error):
            message, data = fixed_message, None
    # HTTP asks a 401 to name the form of key the endpoint takes.
    is_a_refused_key = isinstance(error, InvalidGatewayKeyError)
    return _error_body(
        error.status,
        error.code,
        message,
        request_id=error.request_id,
        data=data,
        headers={"WWW-Authenticate": "Bearer"} if is_a_refused_key else None,
    )


def _error_body(
    status: int,
    code: int,
    message: str,
    request_id: str | int | None = None,
    data: Mapping[str, object] | None = None,
    headers: Mapping[str, str] | None = None,
) -> JSONResponse:
    """Return a JSON-RPC error. Its `id` is null when the request's own was not read."""
    error: dict[str, object] = {"code": code, "message": message}
    if data is not None:
        error["data"] = data
    body = {"jsonrpc": "2.0", "id": request_id, "error": error}
    return JSONResponse(body, status_code=status, headers=headers)
