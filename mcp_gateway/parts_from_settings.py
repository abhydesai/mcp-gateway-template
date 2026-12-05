"""The swap points built from the settings: callers, grants, credentials, approvals."""

from collections.abc import Mapping, Sequence
from hmac import compare_digest

from mcp_gateway.approved_tools_file import ApprovedDefinitions
from mcp_gateway.gateway_settings import CallerSettings
from mcp_gateway.gateway_types import Caller, Grant, ToolName


class SettingsCallerDirectory:
    """Finds a caller by the gateway key its entry in the settings names."""

    def __init__(self, callers: Sequence[CallerSettings]) -> None:
        self._callers = tuple(
            (settings.key.encode(), settings.caller) for settings in callers
        )

    async def find_caller(self, gateway_key: str) -> Caller | None:
        """Return the caller the key belongs to, or None for a key nobody has."""
        sent = gateway_key.encode()
        found = None
        # Every key is compared, each in constant time, so the time this takes does
        # not show whose key the text is close to or how much of it is right.
        for key, caller in self._callers:
            if compare_digest(key, sent):
                found = caller
        return found


class SettingsAccessPolicy:
    """Gives each caller the grants of its entry in the settings, and no other."""

    def __init__(self, callers: Sequence[CallerSettings]) -> None:
        self._grants = {
            settings.caller: tuple(granted.grant for granted in settings.grants)
            for settings in callers
        }

    async def grants_of(self, caller: Caller) -> tuple[Grant, ...]:
        """Return the caller's grants, one per server at most."""
        return self._grants.get(caller, ())

    async def may_call(self, caller: Caller, tool: ToolName) -> bool:
        """Say whether a grant of the caller covers the tool."""
        return any(
            grant.server_name == tool.server_name
            and (grant.tool_names is None or tool.tool_name in grant.tool_names)
            for grant in self._grants.get(caller, ())
        )


class SettingsServerCredentials:
    """Gives the credential that the caller's own grant on the server names."""

    def __init__(self, callers: Sequence[CallerSettings]) -> None:
        self._credentials = {
            (settings.caller, granted.grant.server_name): granted.credential
            for settings in callers
            for granted in settings.grants
        }

    async def credential_for(self, caller: Caller, server_name: str) -> str | None:
        """Return the caller's credential on the server, or None to send none."""
        # A caller with no grant on the server gets none, and never another caller's.
        return self._credentials.get((caller, server_name))


class FileApprovedTools:
    """Gives the definitions of the approved tools file as it was read at the start."""

    def __init__(self, definitions: ApprovedDefinitions) -> None:
        self._definitions = definitions

    async def approved_definition(self, tool: ToolName) -> Mapping[str, object] | None:
        """Return the approved definition of the tool, or None if it has none."""
        return self._definitions.get(tool.server_name, {}).get(tool.tool_name)
