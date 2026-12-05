# Build the gateway

Status: in progress

## What and why

Build the MCP gateway that `docs/SPEC.md` and `docs/spec/gateway.md` describe, in steps
that each end with `npm run check` passing.

## Spec

`docs/SPEC.md` and `docs/spec/gateway.md`. The rule numbers below are the ones in
`docs/spec/gateway.md`.

## Plan

Each step writes the tests for the rules it names first. A review and a merge come at
the end of each stage.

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

- [ ] 5. Tool names and `tools/call`: the split, the access check, the credential, the
      `allowed` record and the server call. Proof: rules 2 (two records), 4 (calls), 7,
      9, 10, 12, 13, 14, 16 and 17.
- [ ] 6. Approved tools, the tool list cache and `tools/list`. Proof: rules 4 (list), 5,
      6, 8, 18 and 19.
- [ ] 7. The rate limiter and the time limit per server. Proof: rules 20 and 21.

Stage 3:

- [ ] 8. The HTTP endpoint on Starlette: the headers, the error bodies and
      `GET /healthz`. Proof: rules 22 and 26, and each row of the errors table, through
      the app in process.
- [ ] 9. The server client on `httpx`. Proof, with `httpx.MockTransport`: the request it
      sends for a list and for a call, a plain reply and a streamed reply read to the
      same result, pages followed to the end, each server failure, and rule 11.
- [ ] 10. The caller directory, the grants, the credentials, the approved tools, the
      recorder and the clock, then the wiring from a settings file. Proof: an app built
      from a settings file answers a list and a call against a made-up transport, and
      writes the records.

Stage 4:

- [ ] 11. The approval command. Proof: rule 27.
- [ ] 12. The two example servers, `examples/gateway.toml` and
      `examples/approved_tools.json`. Proof: rule 28, with the gateway and both servers
      called in process.
- [ ] 13. The README, `gateway.example.toml`, `.env.example`, and the example run by
      hand: the three processes started, then a list and a call sent as each of the
      three callers.

## Open questions

- A tool can mark a parameter with `x-mcp-header` in its `inputSchema`. A client must
  then repeat that parameter in an `Mcp-Param-<name>` header, and a server refuses a
  call where the header is missing. Decide before step 5 how the gateway sends these
  headers to the server: pass on the ones the caller sent, or make them from the call's
  arguments and the approved definition. `ToolServer.call_tool` takes no headers today.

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

## Notes for the next session

Steps 1 to 3 are merged. Step 4 is built on the branch `build-step-4`. Step 5 comes
next, after the open question above is decided.

- `GatewayParts` holds the four parts the handler uses so far: the caller directory, the
  rate limiter, the recorder and the clock. Step 5 adds the access policy, the
  credentials and the tool servers. Step 6 adds the approved tools and the tool list
  cache.
- In the handler `tools/call` and `tools/list` raise `NotImplementedError`. One test in
  `tests/test_handle_mcp_request.py` holds that, and steps 5 and 6 replace it.
- The handler returns the whole JSON-RPC response, with `jsonrpc`, `id` and `result`.
- The `server/discover` result holds no `io.modelcontextprotocol/serverInfo`, which the
  specification says a server should send. Step 8 or 10 can add it once the gateway's
  version can be read at run time.
- The errors table has no row for an error the gateway did not expect. Step 8 gives it
  a status.
