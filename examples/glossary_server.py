"""An example MCP server: one tool over a fixed dictionary, the same for every caller.

Start it with:

    uv run uvicorn --factory examples.glossary_server:create_app_from_environment \
      --port 8102
"""

import os
from collections.abc import Mapping

from starlette.applications import Starlette

from examples.mcp_server_over_http import (
    ExampleTool,
    ToolCallFailedError,
    create_mcp_server_app,
    credential_in,
    text_argument,
)

# The environment variable that holds the one credential the server accepts.
VARIABLE_OF_THE_CREDENTIAL = "GLOSSARY_READ_TOKEN"

MEANING_OF_EACH_TERM = {
    "caller": "An agent, alone or acting for one person, that holds a gateway key.",
    "grant": "What lets a caller use a server: every tool of it, or the named ones.",
    "credential": "What the gateway sends a server in place of the caller's key.",
    "approved tool": "A tool whose definition a person has reviewed and merged.",
}

LOOK_UP_TERM = {
    "name": "look_up_term",
    "description": "Look up what a term of the gateway means.",
    "inputSchema": {
        "type": "object",
        "properties": {"term": {"type": "string"}},
        "required": ["term"],
    },
}


def create_glossary_app(environment: Mapping[str, str]) -> Starlette:
    """Build the glossary server, with its credential read from `environment`."""
    credential = credential_in(environment, VARIABLE_OF_THE_CREDENTIAL)
    return create_mcp_server_app(
        {credential: "a reader"}, [ExampleTool(LOOK_UP_TERM, _look_up_term)]
    )


def create_app_from_environment() -> Starlette:
    """Build the glossary server from the environment of the process, for Uvicorn."""
    return create_glossary_app(os.environ)


def _look_up_term(reader: str, arguments: Mapping[str, object]) -> str:
    meaning = MEANING_OF_EACH_TERM.get(text_argument(arguments, "term").lower())
    if meaning is None:
        raise ToolCallFailedError("The glossary does not hold this term.")
    return meaning
