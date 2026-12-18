"""The official MCP SDK's client against the gateway over the two example servers.

The gateway, its server client and the example servers are written in this repo from
one reading of the MCP revision. This test is the one place where code written
elsewhere speaks to the gateway. The SDK is a development dependency: nothing in
`mcp_gateway/` or in `examples/` imports it.
"""

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from mcp.types import TextContent

from examples.glossary_server import MEANING_OF_EACH_TERM
from mcp_gateway.read_mcp_request import PROTOCOL_VERSION
from tests.test_example_servers import KEY_OF_ALICE, BothExampleServers, gateway_over


async def test_the_sdks_client_connects_lists_the_tools_and_calls_one() -> None:
    servers = BothExampleServers()
    # The SDK's client sends through its own HTTP library, here straight to the app,
    # so the test opens no port.
    http_client = httpx2.AsyncClient(
        transport=httpx2.ASGITransport(app=gateway_over(servers)),
        headers={"Authorization": f"Bearer {KEY_OF_ALICE}"},
    )
    async with http_client:
        transport = streamable_http_client("http://gateway/mcp", http_client=http_client)
        # With no mode given the client asks `server/discover` first and falls back to
        # the `initialize` of earlier revisions, which the gateway does not answer.
        async with Client(transport) as client:
            version = client.protocol_version
            listed = await client.list_tools()
            called = await client.call_tool("glossary__look_up_term", {"term": "grant"})

    assert version == PROTOCOL_VERSION
    assert [tool.name for tool in listed.tools] == [
        "glossary__look_up_term",
        "notes__search_notes",
        "notes__get_note",
    ]
    assert called.is_error is not True
    [content] = called.content
    assert isinstance(content, TextContent)
    assert content.text == MEANING_OF_EACH_TERM["grant"]
