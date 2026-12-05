"""A settings file and an approved tools file for the tests of the built parts."""

import json
from pathlib import Path

from mcp_gateway.gateway_settings import GatewayConfig, load_gateway_config
from mcp_gateway.gateway_types import Caller

SETTINGS = """
approved_tools_file = "approved_tools.json"

[rate_limit]
burst = 20
per_second = 2.0

[[servers]]
name = "notes"
url = "https://notes.example/mcp"
timeout_seconds = 30

[[servers]]
name = "glossary"
url = "https://glossary.example/mcp"
timeout_seconds = 12.5

[[callers]]
agent = "support-agent"
acts_for = "alice"
key_env = "SUPPORT_FOR_ALICE_KEY"

[[callers.grants]]
server = "notes"
tools = ["search_notes", "get_note"]
credential_env = "NOTES_TOKEN_ALICE"

[[callers.grants]]
server = "glossary"

[[callers]]
agent = "support-agent"
acts_for = "bob"
key_env = "SUPPORT_FOR_BOB_KEY"

[[callers.grants]]
server = "notes"
credential_env = "NOTES_TOKEN_BOB"

[[callers]]
agent = "report-agent"
key_env = "REPORT_AGENT_KEY"
"""

KEY_OF_ALICE = "gateway-secret-alice"
KEY_OF_BOB = "gateway-secret-bob"
KEY_OF_THE_REPORT_AGENT = "gateway-secret-report"
NOTES_TOKEN_OF_ALICE = "notes-secret-alice"
NOTES_TOKEN_OF_BOB = "notes-secret-bob"
ENVIRONMENT = {
    "SUPPORT_FOR_ALICE_KEY": KEY_OF_ALICE,
    "SUPPORT_FOR_BOB_KEY": KEY_OF_BOB,
    "REPORT_AGENT_KEY": KEY_OF_THE_REPORT_AGENT,
    "NOTES_TOKEN_ALICE": NOTES_TOKEN_OF_ALICE,
    "NOTES_TOKEN_BOB": NOTES_TOKEN_OF_BOB,
}
AGENT_FOR_ALICE = Caller(agent="support-agent", person="alice")
AGENT_FOR_BOB = Caller(agent="support-agent", person="bob")
REPORT_AGENT = Caller(agent="report-agent", person=None)

GET_NOTE = {"name": "get_note", "description": "Get one note.", "inputSchema": {}}
SEARCH_NOTES = {"name": "search_notes", "inputSchema": {"type": "object"}}
DELETE_NOTE = {"name": "delete_note", "inputSchema": {"type": "object"}}
LOOK_UP_TERM = {"name": "look_up_term", "inputSchema": {"type": "object"}}
# `delete_note` is a tool of the notes server that nobody has approved.
APPROVED_TOOLS = {
    "notes": {"get_note": GET_NOTE, "search_notes": SEARCH_NOTES},
    "glossary": {"look_up_term": LOOK_UP_TERM},
}


def write_settings(folder: Path) -> Path:
    """Write the settings file and its approved tools file, and return the first."""
    (folder / "approved_tools.json").write_text(json.dumps(APPROVED_TOOLS))
    path = folder / "gateway.toml"
    path.write_text(SETTINGS)
    return path


def config_in(folder: Path) -> GatewayConfig:
    return load_gateway_config(write_settings(folder), ENVIRONMENT)
