"""The errors the gateway raises: one for unusable settings, one per refused request."""


class SettingsError(Exception):
    """A settings or approved tools file the gateway cannot use, with the entry named."""


class GatewayError(Exception):
    """A refused or failed request. Each subclass fixes the status and JSON-RPC code."""

    status: int
    code: int

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class InvalidGatewayKeyError(GatewayError):
    status = 401
    code = -32600


class InvalidRequestError(GatewayError):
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
