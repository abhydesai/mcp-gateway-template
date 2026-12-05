"""Loads the settings file, reads each secret from the environment and checks it all."""

import math
import re
import tomllib
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from mcp_gateway.approved_tools_file import ApprovedDefinitions, load_approved_tools_file
from mcp_gateway.gateway_errors import SettingsError
from mcp_gateway.gateway_types import Caller, Grant, Server

# A server name holds no underscore, so a gateway tool name splits in one way only.
SERVER_NAME = re.compile(r"[a-z0-9-]+")


@dataclass(frozen=True)
class RateLimitSettings:
    burst: int
    per_second: float


@dataclass(frozen=True)
class GrantSettings:
    grant: Grant
    credential: str | None = field(repr=False)  # None sends no `Authorization` header


@dataclass(frozen=True)
class CallerSettings:
    caller: Caller
    key: str = field(repr=False)
    grants: tuple[GrantSettings, ...]


@dataclass(frozen=True)
class GatewayConfig:
    rate_limit: RateLimitSettings
    servers: tuple[Server, ...]
    callers: tuple[CallerSettings, ...]
    approved_tools_file: Path
    approved_tools: ApprovedDefinitions


def load_gateway_config(path: Path, environ: Mapping[str, str]) -> GatewayConfig:
    """Read the settings file at `path`, or raise SettingsError naming the entry."""
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        raise SettingsError(f"{path}: the file is missing or cannot be read") from None
    try:
        settings = tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        raise SettingsError(f"{path}: the file is not valid TOML: {error}") from None
    _check_fields_are_known(
        settings, {"approved_tools_file", "rate_limit", "servers", "callers"}, str(path)
    )
    rate_limit = settings.get("rate_limit")
    if not isinstance(rate_limit, dict):
        raise SettingsError("rate_limit: the section is missing")
    _check_fields_are_known(rate_limit, {"burst", "per_second"}, "rate_limit")
    servers = tuple(
        _read_server(entry, _server_entry_words(number, entry))
        for number, entry in _tables(settings.get("servers"), "servers", str(path))
    )
    callers = tuple(
        _read_caller(entry, _caller_entry_words(number, entry), environ)
        for number, entry in _tables(settings.get("callers"), "callers", str(path))
    )
    _check_servers_and_callers(servers, callers)
    # A relative path is taken from the folder of the settings file.
    approved_tools_file = path.parent / _text(settings, "approved_tools_file", str(path))
    return GatewayConfig(
        rate_limit=RateLimitSettings(
            burst=int(_positive_number(rate_limit, "burst", "rate_limit", whole=True)),
            per_second=_positive_number(rate_limit, "per_second", "rate_limit"),
        ),
        servers=servers,
        callers=callers,
        approved_tools_file=approved_tools_file,
        approved_tools=load_approved_tools_file(approved_tools_file),
    )


def _read_server(entry: Mapping[str, Any], where: str) -> Server:
    _check_fields_are_known(entry, {"name", "url", "timeout_seconds"}, where)
    name = _text(entry, "name", where)
    if not SERVER_NAME.fullmatch(name):
        raise SettingsError(
            f'{where}: `name` may hold only lower-case letters, digits and "-"'
        )
    return Server(
        name=name,
        url=_http_url(entry, "url", where),
        timeout_seconds=_positive_number(entry, "timeout_seconds", where),
    )


def _read_caller(
    entry: Mapping[str, Any], where: str, environ: Mapping[str, str]
) -> CallerSettings:
    _check_fields_are_known(entry, {"agent", "acts_for", "key_env", "grants"}, where)
    caller = Caller(
        agent=_text(entry, "agent", where),
        person=_text(entry, "acts_for", where) if "acts_for" in entry else None,
    )
    grants = tuple(
        _read_grant(grant, _grant_entry_words(where, number, grant), environ)
        for number, grant in _tables(entry.get("grants", []), "grants", where)
    )
    key = _secret_from(environ, _text(entry, "key_env", where), where)
    return CallerSettings(caller=caller, key=key, grants=grants)


def _read_grant(
    entry: Mapping[str, Any], where: str, environ: Mapping[str, str]
) -> GrantSettings:
    # A grant with no `tools` gives every tool of the server, so a misspelled `tools`
    # must stop the start and not be skipped.
    _check_fields_are_known(entry, {"server", "tools", "credential_env"}, where)
    server_name = _text(entry, "server", where)
    tool_names = _tool_names(entry["tools"], where) if "tools" in entry else None
    credential = None
    if "credential_env" in entry:
        credential = _secret_from(environ, _text(entry, "credential_env", where), where)
    return GrantSettings(grant=Grant(server_name, tool_names), credential=credential)


def _tool_names(value: Any, where: str) -> frozenset[str]:
    names_are_text = isinstance(value, list) and all(
        isinstance(name, str) and name for name in value
    )
    if not names_are_text or not value:
        raise SettingsError(
            f"{where}: `tools` must be a list of at least one tool name. "
            "Leave it out to grant every tool of the server."
        )
    return frozenset(value)


def _tables(value: Any, name: str, where: str) -> list[tuple[int, Mapping[str, Any]]]:
    """Return each table of a list with its number, counted from one."""
    if not isinstance(value, list) or not all(isinstance(e, dict) for e in value):
        raise SettingsError(f"{where}: `{name}` is missing or is not a list of tables")
    return list(enumerate(value, start=1))


def _server_entry_words(number: int, entry: Mapping[str, Any]) -> str:
    """The words an error uses to name a server: its name, or else its number."""
    name = entry.get("name")
    if isinstance(name, str) and name:
        return f'servers "{name}"'
    return f"servers entry {number}"


def _caller_entry_words(number: int, entry: Mapping[str, Any]) -> str:
    agent, person = entry.get("agent"), entry.get("acts_for")
    if not isinstance(agent, str) or not agent:
        return f"callers entry {number}"
    if isinstance(person, str) and person:
        return f'callers "{agent}" for "{person}"'
    return f'callers "{agent}"'


def _grant_entry_words(caller_words: str, number: int, entry: Mapping[str, Any]) -> str:
    server = entry.get("server")
    if isinstance(server, str) and server:
        return f'{caller_words}, grant on "{server}"'
    return f"{caller_words}, grant {number}"


def _check_fields_are_known(
    entry: Mapping[str, Any], known: set[str], where: str
) -> None:
    for name in entry:
        if name not in known:
            raise SettingsError(f"{where}: `{name}` is not a field the gateway reads")


def _text(entry: Mapping[str, Any], name: str, where: str) -> str:
    if name not in entry:
        raise SettingsError(f"{where}: `{name}` is missing")
    value = entry[name]
    if not isinstance(value, str) or not value:
        raise SettingsError(f"{where}: `{name}` must be text and not empty")
    return value


def _http_url(entry: Mapping[str, Any], name: str, where: str) -> str:
    value = _text(entry, name, where)
    try:
        url = urlsplit(value)
    except ValueError:
        url = None
    if url is None or url.scheme not in ("http", "https") or not url.hostname:
        raise SettingsError(
            f"{where}: `{name}` must start with http:// or https:// and name a host"
        )
    # The settings file holds no secrets, and a URL is shown when the settings print.
    if url.username is not None or url.password is not None:
        raise SettingsError(
            f"{where}: `{name}` must not hold a user name or a password. "
            "Name the credential's environment variable in the grant."
        )
    return value


def _positive_number(
    entry: Mapping[str, Any], name: str, where: str, whole: bool = False
) -> float:
    if name not in entry:
        raise SettingsError(f"{where}: `{name}` is missing")
    value = entry[name]
    kinds = int if whole else (int, float)
    # In Python true is an int, so a boolean is refused by name.
    is_number = isinstance(value, kinds) and not isinstance(value, bool)
    if not is_number or not math.isfinite(value) or value <= 0:
        kind = "a whole number" if whole else "a number"
        raise SettingsError(f"{where}: `{name}` must be {kind} above zero")
    return value


def _secret_from(environ: Mapping[str, str], variable: str, where: str) -> str:
    """Read a gateway key or a server credential from the environment variable named."""
    secret = environ.get(variable, "")
    if not secret:
        raise SettingsError(
            f"{where}: the environment variable {variable} is missing or empty"
        )
    # It is sent as one word of an `Authorization` header, so one with a space or a line
    # break in it, such as one read from a file with its line end, never matches.
    if any(character.isspace() for character in secret):
        raise SettingsError(
            f"{where}: the environment variable {variable} holds a space or a line break"
        )
    return secret


def _caller_words(caller: Caller) -> str:
    if caller.person is None:
        return f'"{caller.agent}"'
    return f'"{caller.agent}" for "{caller.person}"'


def _check_servers_and_callers(
    servers: tuple[Server, ...], callers: tuple[CallerSettings, ...]
) -> None:
    for name, count in Counter(server.name for server in servers).items():
        if count > 1:
            raise SettingsError(f'servers: the name "{name}" is repeated')
    for caller, count in Counter(settings.caller for settings in callers).items():
        if count > 1:
            raise SettingsError(f"callers: {_caller_words(caller)} is repeated")
    server_names = {server.name for server in servers}
    caller_of_key: dict[str, Caller] = {}
    for settings in callers:
        where = f"callers {_caller_words(settings.caller)}"
        granted = [granted.grant.server_name for granted in settings.grants]
        for server_name, count in Counter(granted).items():
            if server_name not in server_names:
                raise SettingsError(
                    f'{where}: a grant names the unknown server "{server_name}"'
                )
            if count > 1:
                raise SettingsError(
                    f'{where}: the server "{server_name}" has more than one grant'
                )
        if settings.key in caller_of_key:
            raise SettingsError(
                f"callers {_caller_words(caller_of_key[settings.key])} and "
                f"{_caller_words(settings.caller)} have the same key"
            )
        caller_of_key[settings.key] = settings.caller
