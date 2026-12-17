# Test the gateway with an MCP client from outside the project

Status: planned

## What and why

The gateway, its server client and both example servers are written in this repo from
one reading of the MCP revision, and the example servers read a request with the
gateway's own function. They can agree with each other and still differ from another
implementation.

The user agreed on 2026-12-17 to one test that uses the official Python MCP SDK as a
development dependency only. The gateway's package still holds no SDK, so the
2026-12-04 entry "the protocol is written by hand, with no MCP SDK" in
`docs/DECISIONS.md` stands.

## Spec

- One test in which the SDK's client connects to the gateway, lists the tools and
  calls one.
- The SDK is in the development dependencies only. Nothing in `mcp_gateway/` or in
  `examples/` imports it.
- The test runs with the other tests in `npm run check` and in CI.

## Plan

- [ ] 1. Check that the official Python MCP SDK speaks the gateway's revision of MCP
      over Streamable HTTP, the one named in `docs/TECH_STACK.md`. If no released
      version does, stop and ask the user.
- [ ] 2. The SDK as a development dependency and the test. Proof: `npm run check`
      passes with the test, and the `check` job passes on GitHub. A difference the
      test finds between the gateway and the SDK's client is reported to the user
      before it is fixed.
- [ ] 3. `docs/TECH_STACK.md` and the spec's section on tests name the test. An entry
      in `docs/DECISIONS.md` and one in `CHANGELOG.md`. Then this file is deleted with
      its row in the README's file table.

## Open questions

None.

## Notes for the next session

Nothing is built yet. Start at step 1.
