"""Rule 28: the gateway over the two example servers, all three called in process."""

import json
import shutil
from dataclasses import dataclass, field
from pathlib import Path

import httpx
from starlette.applications import Starlette

from examples.glossary_server import create_glossary_app
from examples.notes_server import create_notes_app
from mcp_gateway.approve_tools import approve_tools
from mcp_gateway.create_app import create_app
from mcp_gateway.gateway_from_settings import build_gateway_parts, http_client_for_servers
from mcp_gateway.gateway_settings import GatewayConfig, load_gateway_config
from mcp_gateway.gateway_types import Caller
from tests.made_up_parts import mcp_request

EXAMPLES = Path(__file__).parent.parent / "examples"
KEY_OF_ALICE = "gateway-secret-alice"
KEY_OF_BOB = "gateway-secret-bob"
KEY_OF_THE_REPORT_AGENT = "gateway-secret-report"
ENVIRONMENT = {
    "SUPPORT_AGENT_FOR_ALICE_GATEWAY_KEY": KEY_OF_ALICE,
    "SUPPORT_AGENT_FOR_BOB_GATEWAY_KEY": KEY_OF_BOB,
    "REPORT_AGENT_GATEWAY_KEY": KEY_OF_THE_REPORT_AGENT,
    "NOTES_TOKEN_ALICE": "notes-secret-alice",
    "NOTES_TOKEN_BOB": "notes-secret-bob",
    "GLOSSARY_READ_TOKEN": "glossary-secret",
}
PORT_OF_THE_NOTES_SERVER = 8101
PORT_OF_THE_GLOSSARY_SERVER = 8102


@dataclass
class BothExampleServers(httpx.AsyncBaseTransport):
    """Hands each request of the gateway to the example server its port names."""

    ports_asked: list[int | None] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.server_at: dict[int | None, httpx.ASGITransport] = {
            PORT_OF_THE_NOTES_SERVER: httpx.ASGITransport(
                app=create_notes_app(ENVIRONMENT)
            ),
            PORT_OF_THE_GLOSSARY_SERVER: httpx.ASGITransport(
                app=create_glossary_app(ENVIRONMENT)
            ),
        }

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        self.ports_asked.append(request.url.port)
        return await self.server_at[request.url.port].handle_async_request(request)


def example_config(settings_file: Path = EXAMPLES / "gateway.toml") -> GatewayConfig:
    return load_gateway_config(settings_file, ENVIRONMENT)


def gateway_over(servers: BothExampleServers) -> Starlette:
    return create_app(
        build_gateway_parts(example_config(), http_client_for_servers(servers))
    )


async def answer_of(
    app: Starlette, key: str, method: str, **params: object
) -> httpx.Response:
    headers, raw_body = mcp_request(method, 7, **params)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://g") as client:
        return await client.post(
            "/mcp", content=raw_body, headers=headers | {"Authorization": f"Bearer {key}"}
        )


def text_of(response: httpx.Response) -> str:
    """Return the text of a tool result that is not an error."""
    assert response.status_code == 200
    result = response.json()["result"]
    assert result.get("isError") is not True
    [content] = result["content"]
    return content["text"]


async def test_two_people_who_search_the_same_notes_tool_each_get_their_own_notes() -> (
    None
):
    gateway = gateway_over(BothExampleServers())
    search = {"name": "notes__search_notes", "arguments": {"query": "renewal"}}

    for_alice = await answer_of(gateway, KEY_OF_ALICE, "tools/call", **search)
    for_bob = await answer_of(gateway, KEY_OF_BOB, "tools/call", **search)

    assert json.loads(text_of(for_alice)) == [
        {"id": "n1", "title": "Renewal call with Northwind"}
    ]
    assert json.loads(text_of(for_bob)) == [
        {"id": "n3", "title": "Renewal call with Contoso"}
    ]


async def test_a_note_of_another_person_is_answered_like_one_that_does_not_exist() -> (
    None
):
    gateway = gateway_over(BothExampleServers())

    async def note_for_alice(note_id: str) -> httpx.Response:
        return await answer_of(
            gateway,
            KEY_OF_ALICE,
            "tools/call",
            name="notes__get_note",
            arguments={"id": note_id},
        )

    her_own = await note_for_alice("n1")
    of_bob = await note_for_alice("n3")
    of_nobody = await note_for_alice("n999")

    assert json.loads(text_of(her_own))["title"] == "Renewal call with Northwind"
    assert of_bob.json()["result"]["isError"] is True
    assert of_bob.json() == of_nobody.json()
    assert "Contoso" not in of_bob.text


async def test_the_caller_granted_the_glossary_only_lists_and_calls_no_notes_tool() -> (
    None
):
    servers = BothExampleServers()
    gateway = gateway_over(servers)

    listed = await answer_of(gateway, KEY_OF_THE_REPORT_AGENT, "tools/list")
    called = await answer_of(
        gateway,
        KEY_OF_THE_REPORT_AGENT,
        "tools/call",
        name="notes__search_notes",
        arguments={"query": "renewal"},
    )

    assert [tool["name"] for tool in listed.json()["result"]["tools"]] == [
        "glossary__look_up_term"
    ]
    assert called.status_code == 400
    assert "Renewal" not in called.text
    assert PORT_OF_THE_NOTES_SERVER not in servers.ports_asked


async def test_every_caller_of_the_glossary_gets_the_same_answer() -> None:
    gateway = gateway_over(BothExampleServers())
    look_up = {"name": "glossary__look_up_term", "arguments": {"term": "Grant"}}

    answers = [
        text_of(await answer_of(gateway, key, "tools/call", **look_up))
        for key in (KEY_OF_ALICE, KEY_OF_BOB, KEY_OF_THE_REPORT_AGENT)
    ]

    assert len(set(answers)) == 1
    assert "server" in answers[0]


async def test_the_people_of_the_example_list_both_servers_tools() -> None:
    gateway = gateway_over(BothExampleServers())

    listed = await answer_of(gateway, KEY_OF_BOB, "tools/list")

    assert [tool["name"] for tool in listed.json()["result"]["tools"]] == [
        "glossary__look_up_term",
        "notes__search_notes",
        "notes__get_note",
    ]


async def test_an_example_server_answers_401_to_a_credential_it_does_not_know() -> None:
    headers, raw_body = mcp_request("tools/list")
    for app in (create_notes_app(ENVIRONMENT), create_glossary_app(ENVIRONMENT)):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://s") as client:
            # A gateway key is not a credential of a server.
            answer = await client.post(
                "/mcp",
                content=raw_body,
                headers=headers | {"Authorization": f"Bearer {KEY_OF_ALICE}"},
            )

        assert answer.status_code == 401
        assert answer.headers["WWW-Authenticate"] == "Bearer"


async def test_an_example_server_names_the_versions_when_the_version_is_wrong() -> None:
    headers, raw_body = mcp_request("tools/list")
    transport = httpx.ASGITransport(app=create_glossary_app(ENVIRONMENT))
    async with httpx.AsyncClient(transport=transport, base_url="http://s") as client:
        answer = await client.post(
            "/mcp",
            content=raw_body.replace(b"2026-07-28", b"2025-01-01"),
            headers=headers
            | {
                "MCP-Protocol-Version": "2025-01-01",
                "Authorization": f"Bearer {ENVIRONMENT['GLOSSARY_READ_TOKEN']}",
            },
        )

    assert answer.status_code == 400
    assert answer.json()["error"]["data"] == {
        "supported": ["2026-07-28"],
        "requested": "2025-01-01",
    }


async def test_the_examples_approved_tools_file_is_what_the_approval_command_writes(
    tmp_path: Path,
) -> None:
    settings_file = Path(shutil.copy(EXAMPLES / "gateway.toml", tmp_path))
    file = tmp_path / "approved_tools.json"
    file.write_text("{}")
    config = example_config(settings_file)
    http_client = http_client_for_servers(BothExampleServers())

    for server_name in ("notes", "glossary"):
        await approve_tools(
            config, server_name, Caller("support-agent", "alice"), file, http_client
        )

    assert file.read_text() == (EXAMPLES / "approved_tools.json").read_text()
