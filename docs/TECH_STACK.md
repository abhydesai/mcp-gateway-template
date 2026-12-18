# Tech stack

The main technology choices for this repo: one line per choice, saying what it is and why
it was chosen. The dependency files list every package, so this file lists only the
choices a change should not go against.

Update it in the same change that adds or replaces a choice.

## Choices

- Python 3.12. `tomllib` and the typing the code uses are in the standard library.
- Revision 2026-07-28 of MCP over Streamable HTTP, and no other revision. Every request
  stands alone in it, so the gateway keeps no sessions.
- Starlette with Uvicorn for the HTTP service. The gateway has one endpoint, whose body
  is read as bytes after the key and the headers are checked, and the app can be tested
  in process.
- `httpx` for the calls to servers. Its `MockTransport` lets the server client be tested
  with no network, and its ASGI transport lets the gateway call the example servers in
  process.
- No MCP SDK. The gateway answers three methods and sends two, each one POST, and the
  wire format stays visible to a reader of the template.
- The official Python MCP SDK, `mcp` 2.3.0, as a development dependency for one test,
  `tests/test_outside_mcp_client.py`. Its client is code written elsewhere that speaks
  to the gateway. Nothing in `mcp_gateway/` or in `examples/` imports it.
- A stream from a server is read by the server client's own code. The gateway only
  needs the final response of a stream.
- TOML for the settings and JSON for the approved tools file, with every key and
  credential read from the environment. Both files are reviewed as text.
- No database in the gateway. The rate limit and the tool lists are held in memory, and
  records go to the log.
- SQLite from the standard library in the example notes server.
- `uv` to run the app and the tests. It is the Python tool in `docs/agents/CHECKS.md`.
- pytest, `ruff` and `ty` for the checks, as `docs/agents/CHECKS.md` gives for a Python
  backend. This repo has no frontend, so it sets up only that half.
- `pytest-asyncio` to run the async tests. A test is written as `async def`.
