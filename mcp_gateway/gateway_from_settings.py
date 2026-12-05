"""The wiring: the built implementation of each swap point, and the app to start."""

import contextlib
import logging
import os
from collections.abc import AsyncGenerator
from http.cookiejar import CookieJar, DefaultCookiePolicy
from pathlib import Path

import httpx
from starlette.applications import Starlette

from mcp_gateway.create_app import create_app
from mcp_gateway.gateway_settings import GatewayConfig, load_gateway_config
from mcp_gateway.http_tool_server import HttpToolServer
from mcp_gateway.logged_call_recorder import LoggedCallRecorder, records_logger
from mcp_gateway.parts_from_settings import (
    FileApprovedTools,
    SettingsAccessPolicy,
    SettingsCallerDirectory,
    SettingsServerCredentials,
)
from mcp_gateway.swap_points import GatewayParts
from mcp_gateway.system_clock import SystemClock
from mcp_gateway.token_bucket_rate_limiter import TokenBucketRateLimiter
from mcp_gateway.tool_list_cache import ToolListCache

DEFAULT_SETTINGS_FILE = "gateway.toml"


def build_gateway_parts(
    config: GatewayConfig, http_client: httpx.AsyncClient
) -> GatewayParts:
    """Name the built implementation of each swap point. Swap one here."""
    clock = SystemClock()
    return GatewayParts(
        callers=SettingsCallerDirectory(config.callers),
        access=SettingsAccessPolicy(config.callers),
        credentials=SettingsServerCredentials(config.callers),
        approved=FileApprovedTools(config.approved_tools),
        tool_servers={
            server.name: HttpToolServer(server, http_client) for server in config.servers
        },
        tool_lists=ToolListCache(),
        rate_limiter=TokenBucketRateLimiter(
            config.rate_limit.burst, config.rate_limit.per_second, clock
        ),
        recorder=LoggedCallRecorder(),
        clock=clock,
    )


def http_client_for_servers(
    transport: httpx.AsyncBaseTransport | None = None,
) -> httpx.AsyncClient:
    """Return the one client every server is reached with. It keeps no cookies."""
    # All callers share the client. A cookie a server set on one caller's request
    # would be sent with the next caller's, so the client stores none.
    no_cookies = CookieJar(policy=DefaultCookiePolicy(allowed_domains=[]))
    return httpx.AsyncClient(transport=transport, cookies=no_cookies)


def create_app_from_environment() -> Starlette:
    """Build the app from the settings file that `GATEWAY_CONFIG` names.

    Uvicorn starts the gateway with this function as its app factory. Settings the
    gateway cannot use raise `SettingsError` here, so the gateway does not start.
    """
    path = Path(os.environ.get("GATEWAY_CONFIG", DEFAULT_SETTINGS_FILE))
    config = load_gateway_config(path, os.environ)
    _let_the_gateway_log_at_info()
    http_client = http_client_for_servers()

    @contextlib.asynccontextmanager
    async def close_the_client_at_the_end(app: Starlette) -> AsyncGenerator[None]:
        try:
            yield
        finally:
            await http_client.aclose()

    return create_app(
        build_gateway_parts(config, http_client), lifespan=close_the_client_at_the_end
    )


def _let_the_gateway_log_at_info() -> None:
    # The records are logged at INFO. Python shows WARNING and above unless told
    # otherwise, and Uvicorn sets up only its own loggers.
    if not records_logger.hasHandlers():
        # No handler would get a record: none on the records' logger, on
        # `mcp_gateway` or on the root logger. So the process has set up no logging
        # for the records, and the gateway writes to standard error: each record as
        # its JSON alone, which a program can read line by line, and every other
        # line in Python's usual form.
        only_the_message = logging.StreamHandler()
        only_the_message.setFormatter(logging.Formatter("%(message)s"))
        records_logger.addHandler(only_the_message)
        records_logger.propagate = False
        logging.basicConfig()
    logging.getLogger("mcp_gateway").setLevel(logging.INFO)
