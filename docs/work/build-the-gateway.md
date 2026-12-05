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
- [ ] 3. Reading an MCP request: the version, the headers against the body, the
      JSON-RPC body. Proof: rule 22 on the function, and each refused body.
- [ ] 4. The request handler with made-up parts: the key, the request check, the method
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

- The HTTP status for an unknown tool and for the gateway's own refusals, and the exact
  field names of `server/discover` and of a result that asks for more input, to be
  checked against the published specification before steps 3 and 8.

## Notes for the next session

Step 1 is done and merged. Step 2 is built on the branch `build-steps-2-to-4`. Step 3
comes next, on the same branch, after the open question above is checked.

The error classes in `mcp_gateway/gateway_errors.py` hold the statuses of the errors
table as it stands. If the check before step 3 changes a status, change it there too.
