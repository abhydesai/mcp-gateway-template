"""An app built from a settings file, against a made-up transport."""

import io
import json
import logging
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

import httpx
import pytest
from starlette.applications import Starlette

from mcp_gateway import gateway_from_settings
from mcp_gateway.create_app import create_app
from mcp_gateway.gateway_errors import SettingsError
from mcp_gateway.gateway_from_settings import (
    build_gateway_parts,
    create_app_from_environment,
    http_client_for_servers,
)
from tests.made_up_parts import SettableClock, mcp_request
from tests.made_up_settings import (
    DELETE_NOTE,
    ENVIRONMENT,
    GET_NOTE,
    KEY_OF_ALICE,
    KEY_OF_BOB,
    KEY_OF_THE_REPORT_AGENT,
    LOOK_UP_TERM,
    NOTES_TOKEN_OF_ALICE,
    NOTES_TOKEN_OF_BOB,
    SEARCH_NOTES,
    config_in,
    write_settings,
)

A_RESULT = {"resultType": "complete", "content": [{"type": "text", "text": "a note"}]}
TOOLS_OF_EACH_SERVER = {
    "notes.example": [GET_NOTE, SEARCH_NOTES, DELETE_NOTE],
    "glossary.example": [LOOK_UP_TERM],
}


@dataclass
class MadeUpServers:
    """Answers for both servers of the settings, and sets a cookie on every reply."""

    sent: list[httpx.Request] = field(default_factory=list)

    def answer(self, request: httpx.Request) -> httpx.Response:
        self.sent.append(request)
        body = json.loads(request.content)
        if body["method"] == "tools/list":
            result: dict[str, object] = {
                "resultType": "complete",
                "tools": TOOLS_OF_EACH_SERVER[request.url.host],
                "ttlMs": 0,
                "cacheScope": "private",
            }
        else:
            result = A_RESULT
        return httpx.Response(
            200,
            json={"jsonrpc": "2.0", "id": body["id"], "result": result},
            headers={"Set-Cookie": "session=of-the-first-caller; Path=/"},
        )

    def methods_sent_to(self, host: str) -> list[str]:
        return [
            json.loads(request.content)["method"]
            for request in self.sent
            if request.url.host == host
        ]


def app_over(servers: MadeUpServers, folder: Path) -> Starlette:
    """Build the app from a settings file, with the made-up servers behind it."""
    http_client = http_client_for_servers(httpx.MockTransport(servers.answer))
    return create_app(build_gateway_parts(config_in(folder), http_client))


async def answer_of(
    app: Starlette, key: str, headers: dict[str, str], raw_body: bytes
) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://g") as client:
        return await client.post(
            "/mcp", content=raw_body, headers=headers | {"Authorization": f"Bearer {key}"}
        )


def records_in(caplog: pytest.LogCaptureFixture) -> list[dict[str, object]]:
    return [
        json.loads(line.getMessage())
        for line in caplog.records
        if line.name == "mcp_gateway.call_records"
    ]


async def test_an_app_built_from_a_settings_file_answers_a_list_and_records_it(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    servers = MadeUpServers()
    app = app_over(servers, tmp_path)

    with caplog.at_level(logging.INFO):
        response = await answer_of(app, KEY_OF_ALICE, *mcp_request("tools/list"))

    assert response.status_code == 200
    # Granted and approved, by server name and then in the server's order.
    assert [tool["name"] for tool in response.json()["result"]["tools"]] == [
        "glossary__look_up_term",
        "notes__get_note",
        "notes__search_notes",
    ]
    [record] = records_in(caplog)
    assert (record["agent"], record["person"]) == ("support-agent", "alice")
    assert (record["method"], record["outcome"]) == ("tools/list", "ok")


async def test_an_app_built_from_a_settings_file_sends_a_call_and_records_it_twice(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    servers = MadeUpServers()
    app = app_over(servers, tmp_path)
    call = mcp_request("tools/call", name="notes__get_note", arguments={"id": "n1"})

    with caplog.at_level(logging.INFO):
        response = await answer_of(app, KEY_OF_ALICE, *call)

    assert response.status_code == 200
    assert response.json() == {"jsonrpc": "2.0", "id": 7, "result": A_RESULT}
    assert servers.methods_sent_to("notes.example") == ["tools/list", "tools/call"]
    assert servers.methods_sent_to("glossary.example") == []
    sent = servers.sent[-1]
    assert sent.headers["Authorization"] == f"Bearer {NOTES_TOKEN_OF_ALICE}"
    assert json.loads(sent.content)["params"]["name"] == "get_note"
    allowed, last = records_in(caplog)
    assert (allowed["outcome"], last["outcome"]) == ("allowed", "ok")
    assert allowed["request_id"] == last["request_id"]
    assert (last["server_name"], last["tool_name"]) == ("notes", "get_note")


@pytest.mark.parametrize(
    ("key", "name", "outcome"),
    [
        # Granted every tool of the server, and nobody has approved this one.
        (KEY_OF_BOB, "notes__delete_note", "not_approved"),
        (KEY_OF_BOB, "glossary__look_up_term", "refused"),
        (KEY_OF_THE_REPORT_AGENT, "notes__get_note", "refused"),
    ],
)
async def test_an_app_built_from_a_settings_file_refuses_what_the_settings_do_not_give(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, key: str, name: str, outcome: str
) -> None:
    servers = MadeUpServers()
    app = app_over(servers, tmp_path)

    with caplog.at_level(logging.INFO):
        response = await answer_of(app, key, *mcp_request("tools/call", name=name))

    assert response.status_code == 400
    assert "tools/call" not in [
        json.loads(request.content)["method"] for request in servers.sent
    ]
    assert [record["outcome"] for record in records_in(caplog)] == [outcome]


async def test_a_grant_with_no_credential_reaches_its_server_with_none(
    tmp_path: Path,
) -> None:
    servers = MadeUpServers()
    app = app_over(servers, tmp_path)

    await answer_of(app, KEY_OF_ALICE, *mcp_request("tools/list"))

    [to_glossary] = [r for r in servers.sent if r.url.host == "glossary.example"]
    assert "Authorization" not in to_glossary.headers


async def test_a_cookie_a_server_sets_for_one_caller_is_not_sent_for_the_next(
    tmp_path: Path,
) -> None:
    servers = MadeUpServers()
    app = app_over(servers, tmp_path)

    await answer_of(app, KEY_OF_ALICE, *mcp_request("tools/list"))
    await answer_of(app, KEY_OF_BOB, *mcp_request("tools/list"))
    await answer_of(app, KEY_OF_ALICE, *mcp_request("tools/list"))

    to_notes = [r for r in servers.sent if r.url.host == "notes.example"]
    assert [request.headers["Authorization"] for request in to_notes] == [
        f"Bearer {NOTES_TOKEN_OF_ALICE}",
        f"Bearer {NOTES_TOKEN_OF_BOB}",
        f"Bearer {NOTES_TOKEN_OF_ALICE}",
    ]
    assert ["Cookie" in request.headers for request in servers.sent] == [False] * 5


async def test_the_rate_limit_of_the_settings_holds_for_each_caller_on_its_own(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    clock = SettableClock()
    monkeypatch.setattr(gateway_from_settings, "SystemClock", lambda: clock)
    app = app_over(MadeUpServers(), tmp_path)
    a_request = mcp_request("server/discover")

    # The settings give a burst of 20, and 2 requests back each second.
    of_alice = [await answer_of(app, KEY_OF_ALICE, *a_request) for _ in range(21)]
    of_bob = await answer_of(app, KEY_OF_BOB, *a_request)
    clock.time += 0.75
    after_the_wait = [await answer_of(app, KEY_OF_ALICE, *a_request) for _ in range(2)]

    assert [response.status_code for response in of_alice] == [200] * 20 + [429]
    assert of_bob.status_code == 200
    assert [response.status_code for response in after_the_wait] == [200, 429]


@pytest.fixture
def environment_of_the_settings(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Set each secret of the settings, and undo what the app does to the loggers."""
    for name, value in ENVIRONMENT.items():
        monkeypatch.setenv(name, value)
    logger = logging.getLogger("mcp_gateway")
    level = logger.level
    yield
    logger.setLevel(level)


@pytest.mark.usefixtures("environment_of_the_settings")
async def test_the_app_from_the_environment_reads_the_file_gateway_config_names(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GATEWAY_CONFIG", str(write_settings(tmp_path)))

    app = create_app_from_environment()

    # A caller with no grants, so no server is reached.
    listed = await answer_of(app, KEY_OF_THE_REPORT_AGENT, *mcp_request("tools/list"))
    refused = await answer_of(app, "a-key-nobody-has", *mcp_request("tools/list"))
    assert (listed.status_code, listed.json()["result"]["tools"]) == (200, [])
    assert refused.status_code == 401
    # The records are logged at INFO, so the gateway's loggers let that level through.
    assert logging.getLogger("mcp_gateway.call_records").isEnabledFor(logging.INFO)


@pytest.mark.usefixtures("environment_of_the_settings")
async def test_with_no_gateway_config_the_file_is_gateway_toml_in_the_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_settings(tmp_path)
    monkeypatch.delenv("GATEWAY_CONFIG", raising=False)
    monkeypatch.chdir(tmp_path)

    app = create_app_from_environment()

    response = await answer_of(app, KEY_OF_ALICE, *mcp_request("server/discover"))
    assert response.status_code == 200


@pytest.mark.usefixtures("environment_of_the_settings")
def test_settings_the_gateway_cannot_use_stop_the_start(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GATEWAY_CONFIG", str(write_settings(tmp_path)))
    monkeypatch.delenv("NOTES_TOKEN_BOB")

    with pytest.raises(SettingsError, match="NOTES_TOKEN_BOB"):
        create_app_from_environment()


@pytest.mark.usefixtures("environment_of_the_settings")
async def test_the_app_from_the_environment_closes_its_http_client_when_it_stops(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GATEWAY_CONFIG", str(write_settings(tmp_path)))
    http_client = http_client_for_servers()
    monkeypatch.setattr(
        gateway_from_settings, "http_client_for_servers", lambda: http_client
    )

    app = create_app_from_environment()

    async with app.router.lifespan_context(app):
        assert not http_client.is_closed
    assert http_client.is_closed


@pytest.mark.usefixtures("environment_of_the_settings")
async def test_the_app_from_the_environment_closes_its_http_client_after_an_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GATEWAY_CONFIG", str(write_settings(tmp_path)))
    http_client = http_client_for_servers()
    monkeypatch.setattr(
        gateway_from_settings, "http_client_for_servers", lambda: http_client
    )
    app = create_app_from_environment()

    with pytest.raises(RuntimeError):
        async with app.router.lifespan_context(app):
            raise RuntimeError

    assert http_client.is_closed


@pytest.mark.usefixtures("environment_of_the_settings")
async def test_with_no_logging_set_up_the_records_go_to_standard_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("GATEWAY_CONFIG", str(write_settings(tmp_path)))
    # As in a process that has set up no logging: the root logger has no handler.
    monkeypatch.setattr(logging.getLogger(), "handlers", [])

    app = create_app_from_environment()
    await answer_of(app, KEY_OF_THE_REPORT_AGENT, *mcp_request("tools/list"))

    [line] = capsys.readouterr().err.splitlines()
    # Python's usual form: the level and the logger, then the record.
    prefix = "INFO:mcp_gateway.call_records:"
    assert line.startswith(prefix)
    assert json.loads(line.removeprefix(prefix))["outcome"] == "ok"


@pytest.mark.usefixtures("environment_of_the_settings")
async def test_a_handler_the_process_put_on_the_root_logger_is_the_only_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("GATEWAY_CONFIG", str(write_settings(tmp_path)))
    written = io.StringIO()
    of_the_process = logging.StreamHandler(written)
    monkeypatch.setattr(logging.getLogger(), "handlers", [of_the_process])

    app = create_app_from_environment()
    await answer_of(app, KEY_OF_THE_REPORT_AGENT, *mcp_request("tools/list"))

    assert logging.getLogger().handlers == [of_the_process]
    assert json.loads(written.getvalue())["outcome"] == "ok"
    assert capsys.readouterr().err == ""


@pytest.mark.usefixtures("environment_of_the_settings")
async def test_a_handler_the_process_put_on_the_gateways_logger_gets_the_records(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GATEWAY_CONFIG", str(write_settings(tmp_path)))
    # The process has set up the gateway's logger and not the root logger.
    monkeypatch.setattr(logging.getLogger(), "handlers", [])
    written = io.StringIO()
    of_the_process = logging.StreamHandler(written)
    monkeypatch.setattr(logging.getLogger("mcp_gateway"), "handlers", [of_the_process])

    app = create_app_from_environment()
    await answer_of(app, KEY_OF_THE_REPORT_AGENT, *mcp_request("tools/list"))

    assert json.loads(written.getvalue())["outcome"] == "ok"
