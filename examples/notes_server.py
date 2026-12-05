"""An example MCP server: notes in SQLite, each with an owner.

The credential that called decides the owner, and a caller reads only its owner's
notes. Start it with:

    uv run uvicorn --factory examples.notes_server:create_app_from_environment \
      --port 8101
"""

import contextlib
import json
import os
import sqlite3
from collections.abc import Generator, Mapping

from starlette.applications import Starlette

from examples.mcp_server_over_http import (
    ExampleTool,
    ToolCallFailedError,
    create_mcp_server_app,
    credential_in,
    text_argument,
)

# The environment variable that holds each owner's credential.
VARIABLE_OF_EACH_OWNER = {"alice": "NOTES_TOKEN_ALICE", "bob": "NOTES_TOKEN_BOB"}

# The id, the owner, the title and the body of each note the server starts with.
NOTES = [
    (
        "n1",
        "alice",
        "Renewal call with Northwind",
        "Northwind renews in March and asked for a second seat.",
    ),
    ("n2", "alice", "Onboarding checklist", "Send the welcome pack, then book the demo."),
    (
        "n3",
        "bob",
        "Renewal call with Contoso",
        "Contoso wants a quote for two years before the renewal.",
    ),
    ("n4", "bob", "Team offsite", "Book the room for the first week of May."),
]

SEARCH_NOTES = {
    "name": "search_notes",
    "description": "Search the caller's notes by keyword.",
    "inputSchema": {
        "type": "object",
        "properties": {"query": {"type": "string"}},
        "required": ["query"],
    },
}
GET_NOTE = {
    "name": "get_note",
    "description": "Get one of the caller's notes by its id.",
    "inputSchema": {
        "type": "object",
        "properties": {"id": {"type": "string"}},
        "required": ["id"],
    },
}


def create_notes_app(environment: Mapping[str, str]) -> Starlette:
    """Build the notes server, with each owner's credential read from `environment`."""
    # Left out on purpose: a check that the owners' credentials differ. With the same
    # credential in both variables, both people get the notes of one owner.
    owner_of_credential = {
        credential_in(environment, variable): owner
        for owner, variable in VARIABLE_OF_EACH_OWNER.items()
    }
    return create_mcp_server_app(
        owner_of_credential,
        [ExampleTool(SEARCH_NOTES, _search_notes), ExampleTool(GET_NOTE, _get_note)],
    )


def create_app_from_environment() -> Starlette:
    """Build the notes server from the environment of the process, for Uvicorn."""
    return create_notes_app(os.environ)


@contextlib.contextmanager
def _database_with_the_notes() -> Generator[sqlite3.Connection]:
    # In memory and built for each call. The notes are fixed, so the example leaves
    # no file behind and no connection open when the server stops.
    with contextlib.closing(sqlite3.connect(":memory:")) as database:
        database.execute(
            "CREATE TABLE notes (id TEXT PRIMARY KEY, owner TEXT, title TEXT, body TEXT)"
        )
        database.executemany("INSERT INTO notes VALUES (?, ?, ?, ?)", NOTES)
        yield database


# Each query names the owner, so a row of another owner is never read.


def _search_notes(owner: str, arguments: Mapping[str, object]) -> str:
    query = text_argument(arguments, "query")
    with _database_with_the_notes() as database:
        rows = database.execute(
            "SELECT id, title FROM notes WHERE owner = ? "
            "AND instr(lower(title || ' ' || body), lower(?)) > 0 ORDER BY id",
            (owner, query),
        ).fetchall()
    return json.dumps([{"id": note_id, "title": title} for note_id, title in rows])


def _get_note(owner: str, arguments: Mapping[str, object]) -> str:
    note_id = text_argument(arguments, "id")
    with _database_with_the_notes() as database:
        row = database.execute(
            "SELECT title, body FROM notes WHERE owner = ? AND id = ?", (owner, note_id)
        ).fetchone()
    if row is None:
        # The same answer for a note of another owner and for no note at all.
        raise ToolCallFailedError("There is no note with this id.")
    return json.dumps({"id": note_id, "title": row[0], "body": row[1]})
