"""Tests for loading the settings file: rule 24, and rule 11 for its printed form."""

from pathlib import Path

import pytest

from mcp_gateway.gateway_errors import SettingsError
from mcp_gateway.gateway_settings import load_gateway_config
from mcp_gateway.gateway_types import Caller, Grant, Server

USABLE_SETTINGS = """
approved_tools_file = "approved_tools.json"

[rate_limit]
burst = 20
per_second = 2.0

[[servers]]
name = "notes"
url = "http://127.0.0.1:8101/mcp"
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

USABLE_ENVIRONMENT = {
    "SUPPORT_FOR_ALICE_KEY": "gateway-secret-alice",
    "SUPPORT_FOR_BOB_KEY": "gateway-secret-bob",
    "REPORT_AGENT_KEY": "gateway-secret-report",
    "NOTES_TOKEN_ALICE": "notes-secret-alice",
    "NOTES_TOKEN_BOB": "notes-secret-bob",
}

APPROVED_TOOLS = '{"notes": {"get_note": {"name": "get_note"}}}'


def write_settings(folder: Path, text: str) -> Path:
    """Write a settings file and a usable approved tools file beside it."""
    (folder / "approved_tools.json").write_text(APPROVED_TOOLS)
    path = folder / "gateway.toml"
    path.write_text(text)
    return path


def test_a_usable_settings_file_loads_with_each_secret_read_from_the_environment(
    tmp_path: Path,
) -> None:
    config = load_gateway_config(
        write_settings(tmp_path, USABLE_SETTINGS), USABLE_ENVIRONMENT
    )

    assert (config.rate_limit.burst, config.rate_limit.per_second) == (20, 2.0)
    assert config.servers == (
        Server(name="notes", url="http://127.0.0.1:8101/mcp", timeout_seconds=30),
        Server(name="glossary", url="https://glossary.example/mcp", timeout_seconds=12.5),
    )
    alice, bob, report = config.callers
    assert (alice.caller, alice.key) == (
        Caller(agent="support-agent", person="alice"),
        "gateway-secret-alice",
    )
    assert [(g.grant, g.credential) for g in alice.grants] == [
        (Grant("notes", frozenset({"search_notes", "get_note"})), "notes-secret-alice"),
        (Grant("glossary", None), None),
    ]
    assert (bob.caller, bob.key) == (
        Caller(agent="support-agent", person="bob"),
        "gateway-secret-bob",
    )
    assert [(g.grant, g.credential) for g in bob.grants] == [
        (Grant("notes", None), "notes-secret-bob")
    ]
    assert (report.caller, report.key, report.grants) == (
        Caller(agent="report-agent", person=None),
        "gateway-secret-report",
        (),
    )


def test_the_approved_tools_file_is_read_from_beside_the_settings_file(
    tmp_path: Path,
) -> None:
    config = load_gateway_config(
        write_settings(tmp_path, USABLE_SETTINGS), USABLE_ENVIRONMENT
    )

    assert config.approved_tools_file == tmp_path / "approved_tools.json"
    assert config.approved_tools == {"notes": {"get_note": {"name": "get_note"}}}


def test_an_approved_tools_file_that_is_missing_stops_the_start_with_the_file_named(
    tmp_path: Path,
) -> None:
    settings = USABLE_SETTINGS.replace("approved_tools.json", "missing.json")

    with pytest.raises(SettingsError) as stopped:
        load_gateway_config(write_settings(tmp_path, settings), USABLE_ENVIRONMENT)

    assert str(tmp_path / "missing.json") in str(stopped.value)


@pytest.mark.parametrize(
    ("usable", "unusable", "named"),
    [
        ('approved_tools_file = "approved_tools.json"', "", "approved_tools_file"),
        (
            'approved_tools_file = "approved_tools.json"',
            "approved_tools_file = 7",
            "approved_tools_file",
        ),
        ("[rate_limit]\nburst = 20\nper_second = 2.0", "", "rate_limit"),
        ("burst = 20", "burst = 0", "burst"),
        ("burst = 20", 'burst = "20"', "burst"),
        ("burst = 20", "burst = 2.5", "burst"),
        ("burst = 20", "burst = true", "burst"),
        ("per_second = 2.0", "per_second = 0", "per_second"),
        ("per_second = 2.0", "per_second = inf", "per_second"),
        ("per_second = 2.0", "", "per_second"),
        ("timeout_seconds = 12.5", "", 'servers "glossary"'),
        ("timeout_seconds = 12.5", "timeout_seconds = 0", 'servers "glossary"'),
        ("timeout_seconds = 12.5", "timeout_seconds = nan", 'servers "glossary"'),
        ("timeout_seconds = 12.5", 'timeout_seconds = "12.5"', 'servers "glossary"'),
        ('url = "https://glossary.example/mcp"', "", 'servers "glossary"'),
        ('url = "https://glossary.example/mcp"', "url = 7", 'servers "glossary"'),
        (
            'url = "https://glossary.example/mcp"',
            'url = "glossary.example/mcp"',
            'servers "glossary"',
        ),
        (
            'url = "https://glossary.example/mcp"',
            'url = "ftp://glossary.example/mcp"',
            'servers "glossary"',
        ),
        ('url = "https://glossary.example/mcp"', 'url = "https://"', "glossary"),
        ('url = "https://glossary.example/mcp"', 'url = "https://[::1/mcp"', "glossary"),
        ('name = "glossary"', "", "servers entry 2"),
        ('name = "glossary"', 'name = ""', "servers entry 2"),
        ('name = "glossary"', 'name = "Glossary"', 'servers "Glossary"'),
        ('name = "glossary"', 'name = "team_glossary"', 'servers "team_glossary"'),
        ('agent = "report-agent"', "", "callers entry 3"),
        ('agent = "report-agent"', "agent = 7", "callers entry 3"),
        ('key_env = "REPORT_AGENT_KEY"', "", 'callers "report-agent"'),
        ('acts_for = "bob"', 'acts_for = ""', 'callers "support-agent"'),
        ('acts_for = "bob"', "acts_for = 7", 'callers "support-agent"'),
        (
            'key_env = "REPORT_AGENT_KEY"',
            'key_env = "REPORT_AGENT_KEY"\ngrants = "notes"',
            'callers "report-agent"',
        ),
        ('server = "glossary"', "", 'callers "support-agent" for "alice", grant 2'),
        ('server = "glossary"', "server = 7", "grant 2"),
        ('tools = ["search_notes", "get_note"]', "tools = []", 'grant on "notes"'),
        (
            'tools = ["search_notes", "get_note"]',
            'tools = "search_notes"',
            'grant on "notes"',
        ),
        (
            'tools = ["search_notes", "get_note"]',
            'tools = ["search_notes", 7]',
            'grant on "notes"',
        ),
        ('tools = ["search_notes", "get_note"]', 'tools = [""]', 'grant on "notes"'),
        (
            'credential_env = "NOTES_TOKEN_BOB"',
            "credential_env = 7",
            'callers "support-agent" for "bob", grant on "notes"',
        ),
    ],
)
def test_a_missing_field_or_an_unusable_value_stops_the_start_with_the_entry_named(
    tmp_path: Path, usable: str, unusable: str, named: str
) -> None:
    assert USABLE_SETTINGS.count(usable) == 1
    settings = USABLE_SETTINGS.replace(usable, unusable)

    with pytest.raises(SettingsError) as stopped:
        load_gateway_config(write_settings(tmp_path, settings), USABLE_ENVIRONMENT)

    assert named in str(stopped.value)


@pytest.mark.parametrize(
    ("usable", "with_unknown_field", "unknown_field", "entry"),
    [
        ("[rate_limit]", 'log_level = "debug"\n[rate_limit]', "log_level", ""),
        ("burst = 20", "burst = 20\nper_minute = 60", "per_minute", "rate_limit"),
        ("timeout_seconds = 12.5", "timeout = 12.5", "timeout", 'servers "glossary"'),
        ('acts_for = "bob"', 'person = "bob"', "person", 'callers "support-agent"'),
        # Without this check the misspelled grant would give every tool of the server.
        (
            'tools = ["search_notes", "get_note"]',
            'tool = ["search_notes", "get_note"]',
            "tool",
            'grant on "notes"',
        ),
    ],
)
def test_a_field_the_gateway_does_not_read_stops_the_start_with_the_field_named(
    tmp_path: Path, usable: str, with_unknown_field: str, unknown_field: str, entry: str
) -> None:
    assert USABLE_SETTINGS.count(usable) == 1
    settings = USABLE_SETTINGS.replace(usable, with_unknown_field)

    with pytest.raises(SettingsError) as stopped:
        load_gateway_config(write_settings(tmp_path, settings), USABLE_ENVIRONMENT)

    assert f"`{unknown_field}`" in str(stopped.value)
    assert entry in str(stopped.value)


def test_a_server_url_that_holds_a_password_stops_the_start_and_is_not_shown(
    tmp_path: Path,
) -> None:
    settings = USABLE_SETTINGS.replace(
        "https://glossary.example/mcp", "https://reader:url-secret@glossary.example/mcp"
    )

    with pytest.raises(SettingsError) as stopped:
        load_gateway_config(write_settings(tmp_path, settings), USABLE_ENVIRONMENT)

    assert 'servers "glossary"' in str(stopped.value)
    assert "url-secret" not in str(stopped.value)


def test_a_repeated_server_name_stops_the_start_with_the_name_given(
    tmp_path: Path,
) -> None:
    settings = USABLE_SETTINGS.replace('name = "glossary"', 'name = "notes"')

    with pytest.raises(SettingsError) as stopped:
        load_gateway_config(write_settings(tmp_path, settings), USABLE_ENVIRONMENT)

    assert "servers" in str(stopped.value)
    assert '"notes"' in str(stopped.value)


def test_two_callers_with_the_same_agent_and_person_stop_the_start_with_both_named(
    tmp_path: Path,
) -> None:
    settings = USABLE_SETTINGS.replace('acts_for = "bob"', 'acts_for = "alice"')

    with pytest.raises(SettingsError) as stopped:
        load_gateway_config(write_settings(tmp_path, settings), USABLE_ENVIRONMENT)

    assert '"support-agent" for "alice"' in str(stopped.value)


def test_a_grant_that_names_an_unknown_server_stops_the_start_with_the_caller_named(
    tmp_path: Path,
) -> None:
    settings = USABLE_SETTINGS.replace('server = "glossary"', 'server = "wiki"')

    with pytest.raises(SettingsError) as stopped:
        load_gateway_config(write_settings(tmp_path, settings), USABLE_ENVIRONMENT)

    assert 'callers "support-agent" for "alice"' in str(stopped.value)
    assert '"wiki"' in str(stopped.value)


def test_two_grants_of_one_caller_on_one_server_stop_the_start_with_the_caller_named(
    tmp_path: Path,
) -> None:
    settings = USABLE_SETTINGS.replace('server = "glossary"', 'server = "notes"')

    with pytest.raises(SettingsError) as stopped:
        load_gateway_config(write_settings(tmp_path, settings), USABLE_ENVIRONMENT)

    assert 'callers "support-agent" for "alice"' in str(stopped.value)
    assert '"notes"' in str(stopped.value)


@pytest.mark.parametrize(
    ("variable", "entry"),
    [
        ("SUPPORT_FOR_BOB_KEY", 'callers "support-agent" for "bob"'),
        ("NOTES_TOKEN_BOB", 'callers "support-agent" for "bob", grant on "notes"'),
    ],
)
@pytest.mark.parametrize("unusable_value", [None, "", "a-secret\n", "a secret"])
def test_an_environment_variable_that_is_no_usable_secret_stops_the_start(
    tmp_path: Path, variable: str, entry: str, unusable_value: str | None
) -> None:
    environment = {k: v for k, v in USABLE_ENVIRONMENT.items() if k != variable}
    if unusable_value is not None:
        environment[variable] = unusable_value

    with pytest.raises(SettingsError) as stopped:
        load_gateway_config(write_settings(tmp_path, USABLE_SETTINGS), environment)

    assert entry in str(stopped.value)
    assert variable in str(stopped.value)
    assert "secret" not in str(stopped.value)


def test_two_callers_with_the_same_key_stop_the_start_with_both_named_and_no_key_shown(
    tmp_path: Path,
) -> None:
    environment = USABLE_ENVIRONMENT | {"REPORT_AGENT_KEY": "gateway-secret-alice"}

    with pytest.raises(SettingsError) as stopped:
        load_gateway_config(write_settings(tmp_path, USABLE_SETTINGS), environment)

    assert '"support-agent" for "alice"' in str(stopped.value)
    assert '"report-agent"' in str(stopped.value)
    assert "gateway-secret-alice" not in str(stopped.value)


def test_two_callers_may_hold_the_same_credential_on_a_server(tmp_path: Path) -> None:
    environment = USABLE_ENVIRONMENT | {"NOTES_TOKEN_BOB": "notes-secret-alice"}

    config = load_gateway_config(write_settings(tmp_path, USABLE_SETTINGS), environment)

    assert config.callers[1].grants[0].credential == "notes-secret-alice"


def test_a_settings_file_that_is_missing_stops_the_start_with_the_file_named(
    tmp_path: Path,
) -> None:
    missing = tmp_path / "gateway.toml"

    with pytest.raises(SettingsError) as stopped:
        load_gateway_config(missing, USABLE_ENVIRONMENT)

    assert str(missing) in str(stopped.value)


def test_a_settings_file_that_is_not_utf_8_text_stops_the_start_with_the_file_named(
    tmp_path: Path,
) -> None:
    path = tmp_path / "gateway.toml"
    path.write_bytes(b"[rate_limit]\nburst = 20  # \xff\n")

    with pytest.raises(SettingsError) as stopped:
        load_gateway_config(path, USABLE_ENVIRONMENT)

    assert str(path) in str(stopped.value)


def test_a_settings_file_that_is_not_valid_toml_stops_the_start_with_the_file_named(
    tmp_path: Path,
) -> None:
    path = write_settings(tmp_path, "[rate_limit\nburst = 20\n")

    with pytest.raises(SettingsError) as stopped:
        load_gateway_config(path, USABLE_ENVIRONMENT)

    assert str(path) in str(stopped.value)


def test_the_printed_form_of_the_settings_holds_no_key_and_no_credential(
    tmp_path: Path,
) -> None:
    config = load_gateway_config(
        write_settings(tmp_path, USABLE_SETTINGS), USABLE_ENVIRONMENT
    )

    printed = f"{config!r} {config} {config.callers!r} {config.callers[0].grants!r}"

    for secret in USABLE_ENVIRONMENT.values():
        assert secret not in printed
    assert "support-agent" in printed
