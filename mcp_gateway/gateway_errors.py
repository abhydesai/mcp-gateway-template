"""The errors the gateway raises: one for unusable settings, one per refused request."""

from collections.abc import Mapping


class SettingsError(Exception):
    """A settings or approved tools file the gateway cannot use, with the entry named."""


class ApprovalError(Exception):
    """A server's tool list the approval command does not write, with the reason."""


class GatewayError(Exception):
    """A refused or failed request. Each subclass fixes the status and JSON-RPC code."""

    status: int
    code: int

    def __init__(self, message: str, data: Mapping[str, object] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.data = data  # sent as `error.data` when the specification names one
        self.request_id: str | int | None = None  # the request's `id`, once it is read


class InvalidGatewayKeyError(GatewayError):
    status = 401
    code = -32600


class InvalidJsonError(GatewayError):
    status = 400
    code = -32700


class InvalidRequestError(GatewayError):
    """A body that is JSON and is not one JSON-RPC request."""

    status = 400
    code = -32600


class InvalidParamsError(GatewayError):
    status = 400
    code = -32602


class UnsupportedProtocolVersionError(GatewayError):
    status = 400
    code = -32022


class HeaderMismatchError(GatewayError):
    status = 400
    code = -32020


class UnknownMethodError(GatewayError):
    status = 404
    code = -32601


class UnknownToolError(GatewayError):
    """Also raised for a tool with no grant or no approval, so the answers are equal."""

    status = 400
    code = -32602


class RateLimitedError(GatewayError):
    status = 429
    code = -32603


class CallNotRecordedError(GatewayError):
    status = 503
    code = -32603


class ServerTimeoutError(GatewayError):
    status = 504
    code = -32603


class ServerFailedError(GatewayError):
    status = 502
    code = -32603


class ServerAnsweredWithErrorError(GatewayError):
    """A server's JSON-RPC error for a call, passed on with the server's code."""

    status = 400

    def __init__(self, code: int) -> None:
        # The message is the gateway's own: the server's message and data are not kept.
        super().__init__("The server answered the call with an error.")
        self.code = code
