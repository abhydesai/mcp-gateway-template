"""Tests for loading the approved tools file: rule 24."""

import json
from pathlib import Path

import pytest

from mcp_gateway.approved_tools_file import load_approved_tools_file
from mcp_gateway.gateway_errors import SettingsError

SEARCH_NOTES = {
    "name": "search_notes",
    "description": "Search the caller's notes by keyword.",
    "inputSchema": {"type": "object", "properties": {"query": {"type": "string"}}},
}


def write_approved_tools(folder: Path, text: str) -> Path:
    path = folder / "approved_tools.json"
    path.write_text(text)
    return path


def test_a_usable_file_loads_each_definition_as_it_is_written(tmp_path: Path) -> None:
    written = {"notes": {"search_notes": SEARCH_NOTES}, "glossary": {}}

    approved = load_approved_tools_file(
        write_approved_tools(tmp_path, json.dumps(written))
    )

    assert approved == written


def test_a_file_that_is_missing_stops_the_start_with_the_file_named(
    tmp_path: Path,
) -> None:
    missing = tmp_path / "approved_tools.json"

    with pytest.raises(SettingsError) as stopped:
        load_approved_tools_file(missing)

    assert str(missing) in str(stopped.value)


def test_a_file_that_is_not_utf_8_text_stops_the_start_with_the_file_named(
    tmp_path: Path,
) -> None:
    path = tmp_path / "approved_tools.json"
    path.write_bytes(b'{"notes": {"\xff": {}}}')

    with pytest.raises(SettingsError) as stopped:
        load_approved_tools_file(path)

    assert str(path) in str(stopped.value)


@pytest.mark.parametrize(
    ("text", "named"),
    [
        ('{"notes": ', "JSON"),
        ("[]", "object"),
        ('{"notes": ["search_notes"]}', '"notes"'),
        ('{"notes": {"search_notes": "Search the notes."}}', '"search_notes"'),
        ('{"notes": {"search_notes": {"description": "No name."}}}', '"search_notes"'),
        ('{"notes": {"search_notes": {"name": "get_note"}}}', '"search_notes"'),
        ('{"notes": {}, "notes": {}}', '"notes"'),
        ('{"notes": {"get_note": {"name": "get_note", "maximum": NaN}}}', "NaN"),
        (
            '{"notes": {"get_note": {"name": "get_note", "maximum": Infinity}}}',
            "Infinity",
        ),
        (
            (
                '{"notes": {"get_note": {"name": "get_note"},'
                ' "get_note": {"name": "get_note", "description": "Changed."}}}'
            ),
            '"get_note"',
        ),
        (
            (
                '{"notes": {"get_note": {"name": "get_note",'
                ' "description": "One.", "description": "Two."}}}'
            ),
            '"description"',
        ),
    ],
)
def test_an_unusable_file_stops_the_start_with_the_file_and_the_entry_named(
    tmp_path: Path, text: str, named: str
) -> None:
    path = write_approved_tools(tmp_path, text)

    with pytest.raises(SettingsError) as stopped:
        load_approved_tools_file(path)

    assert str(path) in str(stopped.value)
    assert named in str(stopped.value)
