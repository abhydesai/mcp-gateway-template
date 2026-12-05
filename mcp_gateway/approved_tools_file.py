"""Loads the approved tools file: each server's approved tool definitions."""

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from mcp_gateway.gateway_errors import SettingsError

# Server name, then the tool's own name, then the definition as the server listed it.
ApprovedDefinitions = Mapping[str, Mapping[str, Mapping[str, object]]]


class _NotUsableJsonError(ValueError):
    pass


def load_approved_tools_file(path: Path) -> ApprovedDefinitions:
    """Read the approved tools file at `path`, or raise SettingsError naming the entry."""
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        raise SettingsError(
            f"{path}: the approved tools file is missing or cannot be read"
        ) from None
    try:
        servers = json.loads(
            text,
            object_pairs_hook=_object_without_repeated_keys,
            parse_constant=_refuse_constant,
        )
    except json.JSONDecodeError as error:
        raise SettingsError(f"{path}: the file is not valid JSON: {error}") from None
    except _NotUsableJsonError as error:
        raise SettingsError(f"{path}: {error}") from None
    if not isinstance(servers, dict):
        raise SettingsError(f"{path}: the file must hold an object with a key per server")
    for server_name, tools in servers.items():
        if not isinstance(tools, dict):
            raise SettingsError(
                f'{path}: "{server_name}" must hold an object with a key per tool'
            )
        for tool_name, definition in tools.items():
            if not isinstance(definition, dict) or definition.get("name") != tool_name:
                raise SettingsError(
                    f'{path}: "{server_name}" tool "{tool_name}" must hold a tool '
                    f'definition whose `name` is "{tool_name}"'
                )
    return servers


def _object_without_repeated_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    # `json` keeps the last value of a repeated key and drops the others without a word,
    # so a reviewer could read one definition of a tool while the gateway uses another.
    loaded: dict[str, Any] = {}
    for key, value in pairs:
        if key in loaded:
            raise _NotUsableJsonError(f'the key "{key}" is repeated in one object')
        loaded[key] = value
    return loaded


def _refuse_constant(constant: str) -> None:
    # `json` reads NaN and Infinity, which are not JSON. A definition that holds NaN
    # equals no definition a server lists, so its tool would be withheld with no reason.
    raise _NotUsableJsonError(f"{constant} is not a JSON value")
