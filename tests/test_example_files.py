"""The example files: both settings files load with the names `.env.example` holds."""

import shutil
from pathlib import Path

from examples.glossary_server import create_glossary_app
from examples.notes_server import create_notes_app
from mcp_gateway.gateway_settings import load_gateway_config

REPO = Path(__file__).parent.parent


def names_in_the_example_env_file() -> list[str]:
    lines = (REPO / ".env.example").read_text().splitlines()
    return [line.split("=")[0] for line in lines if line and not line.startswith("#")]


def made_up_environment() -> dict[str, str]:
    return {
        name: f"made-up-value-{number}"
        for number, name in enumerate(names_in_the_example_env_file())
    }


def test_the_example_settings_load_with_the_names_the_example_env_file_holds(
    tmp_path: Path,
) -> None:
    settings_file = Path(shutil.copy(REPO / "gateway.example.toml", tmp_path))
    (tmp_path / "approved_tools.json").write_text("{}")

    config = load_gateway_config(settings_file, made_up_environment())

    assert [server.name for server in config.servers] == ["your-server"]


def test_the_settings_of_the_example_servers_load_with_the_same_names() -> None:
    config = load_gateway_config(
        REPO / "examples" / "gateway.toml", made_up_environment()
    )

    assert [server.name for server in config.servers] == ["notes", "glossary"]


def test_both_example_servers_start_with_the_names_the_example_env_file_holds() -> None:
    # A server stops its start when a variable it reads is not set.
    assert create_notes_app(made_up_environment())
    assert create_glossary_app(made_up_environment())


def test_the_example_env_file_holds_names_and_no_value() -> None:
    lines = (REPO / ".env.example").read_text().splitlines()
    values = [line.split("=", 1)[1] for line in lines if "=" in line and line[0] != "#"]

    assert values
    assert all(value == "" for value in values)
