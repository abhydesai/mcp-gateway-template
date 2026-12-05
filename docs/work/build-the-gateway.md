# Build the gateway

Status: in progress

## What and why

Build the MCP gateway that `docs/SPEC.md` and `docs/spec/gateway.md` describe, in steps
that each end with `npm run check` passing.

## Spec

`docs/SPEC.md` and `docs/spec/gateway.md`. The rule numbers below are the ones in
`docs/spec/gateway.md`.

## Plan

Each step writes the tests for the rules it names first. A review and a merge came at
the end of each stage up to step 8, and come at the end of each build step from step 9.

Stage 1:

- [x] 1. The checks, the hooks and the CI workflow for the Python half, as
      `docs/agents/CHECKS.md` describes. Proof: `npm run check` passes locally and the
      `check` job passes on GitHub.
- [x] 2. The types, the errors, the settings loader and the approved tools file loader.
      Proof: rule 24, and rule 11 for the printed form of the settings.
- [x] 3. Reading an MCP request: the version, the headers against the body, the
      JSON-RPC body. Proof: rule 22 on the function, and each refused body.
- [x] 4. The request handler with made-up parts: the key, the request check, the method
      choice, `server/discover` and the last record. Proof: rules 1, 2 (one record), 3,
      15, 23 and 25.

Stage 2:

- [x] 5. Tool names and `tools/call`: the split, the access check, the credential, the
      `allowed` record and the server call. Proof: rules 2 (two records), 4 (calls), 7,
      9, 10, 12, 13, 14, 16 and 17.
- [x] 6. Approved tools, the tool list cache and `tools/list`. Proof: rules 4 (list), 5,
      6, 8, 18 and 19.
- [x] 7. The rate limiter and the time limit per server. Proof: rules 20 and 21.

Stage 3:

- [x] 8. The HTTP endpoint on Starlette: the headers, the error bodies and
      `GET /healthz`. Proof: rules 22 and 26, and each row of the errors table, through
      the app in process.
- [x] 9. The server client on `httpx`. Proof, with `httpx.MockTransport`: the request it
      sends for a list and for a call, a plain reply and a streamed reply read to the
      same result, pages followed to the end, each server failure, and rule 11.
- [x] 10. The caller directory, the grants, the credentials, the approved tools, the
      recorder and the clock, then the wiring from a settings file. Proof: an app built
      from a settings file answers a list and a call against a made-up transport, and
      writes the records.

Stage 4:

- [x] 11. The approval command. Proof: rule 27.
- [x] 12. The two example servers, `examples/gateway.toml` and
      `examples/approved_tools.json`. Proof: rule 28, with the gateway and both servers
      called in process.
- [x] 13. The README, `gateway.example.toml`, `.env.example`, and the example run by
      hand: the three processes started, then a list and a call sent as each of the
      three callers.

## Open questions

None.

Checked against the published specification on 2026-12-04, for the steps that use them:

- Every result holds `resultType`, which is `complete` or `input_required`. A result
  with no `resultType` counts as `complete`.
- The `server/discover` result holds `resultType`, `supportedVersions`, `capabilities`,
  `ttlMs` and `cacheScope`, and may hold `instructions`. The server's name and version
  go in `_meta` under `io.modelcontextprotocol/serverInfo`.
- The `tools/list` result holds `resultType`, `tools`, `ttlMs`, `cacheScope` (`public`
  or `private`) and, when more pages follow, `nextCursor`. The next page is asked for
  with `params.cursor`.
- A result that asks for more input holds `inputRequests`, `requestState` or both. The
  caller sends the call again with a new `id`, with `params.inputResponses` and with
  `params.requestState` as it came.
- A client sends `Accept: application/json, text/event-stream`, and a server answers a
  request with either kind.

Checked on 2026-12-05, for the server client:

- The revision has no session, no `Mcp-Session-Id` header and no handshake.
- `Mcp-Name` goes on a `tools/call` and not on a `tools/list`.
- In a stream a server may send notices that relate to the request before the
  response, and no requests of its own. The response should end the stream. A comment
  line keeps the connection open and is ignored. The specification does not give the
  format of an event, so the client reads the event stream format as HTML defines it.
- A stream cannot be resumed. A client whose stream breaks sends the request again
  with a new `id`. The gateway does not, because a call is sent once.
- A cursor is opaque text, an empty one is still a cursor, and a missing `nextCursor`
  ends the list. Every page of a list has the same `cacheScope`.
- A missing `ttlMs` counts as 0, and so does a negative one. The specification gives
  no default for a missing `cacheScope`. The client does not keep a list that lacks
  either field, and reads it as `private`.
- A `resultType` the client does not know is not valid.
- The specification gives a status for a few JSON-RPC errors only (400 for a header
  that disagrees, a wrong version and a missing `_meta` field, 404 for an unknown
  method), and none for what a client does on 429 or 5xx.

## Notes for the next session

Steps 1 to 12 are merged. Step 13 is built on the branch `build-step-13`. It is the
last step. The first version is cut after it.

- The example was run by hand on 2026-12-05 with the README's commands: the notes
  server on port 8101, the glossary server on port 8102 and the gateway on port 8000,
  then a list and a call with each of the three gateway keys. The table in the
  README's "Send a request" section holds what came back. The steps of "Put your own
  server behind the gateway" were run against the notes server.

- Each example server starts with `uv run uvicorn --factory
  examples.notes_server:create_app_from_environment --port 8101` (and
  `examples.glossary_server` on port 8102), and the gateway with
  `GATEWAY_CONFIG=examples/gateway.toml`. `docs/spec/gateway.md` lists the six
  environment variables the three processes read, for `.env.example`.
- A test in `tests/test_example_servers.py` fails when `examples/approved_tools.json`
  differs from what the approval command writes from the two servers.

- `GatewayParts` holds every part the handler uses: the caller directory, the access
  policy, the credentials, the approved tools, the tool servers, the tool list cache,
  the rate limiter, the recorder and the clock.
- `answer_in_time` in `mcp_gateway/server_time_limit.py` holds one wait on a server
  to the `timeout_seconds` its `ToolServer` gives. The server client of step 9 takes
  its `timeout_seconds` from the server's entry in the settings.
- `create_app` in `mcp_gateway/create_app.py` takes `GatewayParts`, and a `lifespan`
  that the wiring uses to close its `httpx` client.
- `build_gateway_parts` in `mcp_gateway/gateway_from_settings.py` takes a
  `GatewayConfig` and an `httpx.AsyncClient`. The approval command of step 11 and the
  example of step 12 can build their parts with it. `http_client_for_servers` gives
  the client, which stores no cookies, and takes a transport for a test.
- `HttpToolServer` in `mcp_gateway/http_tool_server.py` sends no
  `io.modelcontextprotocol/clientInfo`, which the specification says a client should
  send. It needs the gateway's version, and the package is not installed, so its
  version cannot be read at run time yet.
- The records go to the logger `mcp_gateway.call_records`. The README of step 13 can
  show a record line and the command that starts the gateway.
- The app replaces the message of `ServerFailedError` and `ServerTimeoutError` with a
  fixed text. `ServerAnsweredWithErrorError` holds a server's code and a message the
  gateway wrote, so the app sends it as it is.
- `without_its_text` in `mcp_gateway/error_without_its_text.py` gives a log line an
  error's class and stack and leaves its text out. Every log line the gateway writes
  for an error uses it.
- A request cancelled while its last record is written waits for the write, in
  `_write_last_record`. Step 8 checked this under the endpoint. On the app as built,
  a cancelled request waits idle and ends when the record is written. Under
  Starlette's `BaseHTTPMiddleware`, or any other anyio cancel scope, the request is
  cancelled again on each pass of the loop, so the wait keeps the loop busy until the
  recorder returns. The record is still written and the request still ends. The app
  has no such middleware, and the comment at `_write_last_record` says so.
- A made-up tool server in `tests/made_up_parts.py` that a test gives no tools lists
  the usual ones of its place in `MadeUpGateway`, all approved.
- The record of a tool call that is rate-limited names its server and its tool, because
  the name is split before the rate limit.
- The handler returns the whole JSON-RPC response, with `jsonrpc`, `id` and `result`.
- The `server/discover` result holds no `io.modelcontextprotocol/serverInfo`, which the
  specification says a server should send. It waits on the same version as
  `clientInfo`.
