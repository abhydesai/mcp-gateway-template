# MCP gateway template

A small MCP gateway to start from: one MCP endpoint that a company's agents connect to
instead of connecting to each MCP server directly. MCP, the Model Context Protocol, is
how an agent lists and calls the tools a server offers.

The gateway exists to control access. It decides which caller may see and call which
tools, serves only tools whose definitions a person has approved, reaches each server
under a credential chosen for the caller, and records every call before it is made.

The gateway controls access only when each server refuses calls that do not come
through it. An agent that reaches a server directly, and is accepted there, passes no
grant, no approval and no record.

It is a template, not a finished product. It builds the least that makes a gateway work,
puts each part that differs between uses behind a swap point, and lists what it leaves
out and where each would attach.

## What it does

- **One endpoint for every agent.** An agent connects to the gateway as if it were one
  MCP server and sees the tools of every server behind it, each name prefixed with its
  server's name.
- **A key per caller.** A caller is an agent, and optionally the person it acts for.
- **Grants.** Each caller is granted whole servers or named tools, and nothing by
  default. The grant is checked when the tools are listed and again on every call.
- **Approved tools.** A tool whose definition is new or changed is withheld until a
  person approves it. A command writes the approved tools file from a server's tool list.
- **A credential per caller and server.** The gateway reaches each server under a
  credential chosen for the caller, so the server's own permissions decide which data
  comes back.
- **Call records.** A record that a call was allowed is written before the call is sent.
- **Limits.** Each caller has a rate limit, and each server a time limit.
- **Two example servers**, so the gateway can be tried on a fresh clone.

It does not sign callers in through an identity provider, and it serves tools only, not
resources or prompts. The full list of what is left out is in the
["Not built" table of `docs/SPEC.md`](docs/SPEC.md#not-built-and-where-each-attaches).

## How it works

![The path of one tool call through the gateway](docs/images/architecture.svg)

The diagram follows one tool call. A request to list tools takes the same first steps,
then reads the tool list of each server the caller has a grant on and returns the tools
that are both granted and approved. The steps are described in `docs/SPEC.md`.

## Make it your own

1. Create a new repo from this one, under your gateway's own name.
2. Open a coding agent in the repo and say what the gateway is for.

The agent then follows `docs/agents/START.md`. It takes these steps, which you can also
take by hand:

1. It asks about the use: the MCP servers that go behind the gateway, the agents that
   will call it and the people they act for, how a caller proves who it is, how many
   copies will run, and what you need to know about calls afterwards.
2. It runs the gateway as it is, with the two example servers.
3. It compares your answers with what is built, and lists which parts your use needs
   replaced or added. You agree the list before any code changes. For many uses the
   list is empty and only the settings and the approved tools file change.
4. It makes the repo yours: the name, the README, the spec's overview, the changelog,
   your own `gateway.toml` and your own approved tools file.
5. It plans the first piece of work, if there is one.

## Try the example

`examples/` holds two MCP servers for trying the gateway on one machine, and the
settings that put both behind it. The notes server holds notes that each belong to
alice or to bob. The glossary server is the same for everyone. The settings give the
gateway three callers:

| Caller | Variable of its gateway key | Its grants |
|---|---|---|
| `support-agent` acting for alice | `SUPPORT_AGENT_FOR_ALICE_GATEWAY_KEY` | The notes, under alice's credential, and the glossary |
| `support-agent` acting for bob | `SUPPORT_AGENT_FOR_BOB_GATEWAY_KEY` | The notes, under bob's credential, and the glossary |
| `report-agent`, which acts for nobody | `REPORT_AGENT_GATEWAY_KEY` | The glossary |

The example needs Python 3.12 or later and [uv](https://docs.astral.sh/uv/).

1. Copy the file that names the keys and the credentials:

   ```sh
   cp .env.example .env
   ```

2. In `.env`, make up a different value for each of the first six variables. `.env`
   is git-ignored.
3. Start the two servers and the gateway, each in its own terminal:

   ```sh
   uv run --env-file .env uvicorn --factory \
     examples.notes_server:create_app_from_environment --port 8101
   ```

   ```sh
   uv run --env-file .env uvicorn --factory \
     examples.glossary_server:create_app_from_environment --port 8102
   ```

   ```sh
   GATEWAY_CONFIG=examples/gateway.toml uv run --env-file .env uvicorn --factory \
     mcp_gateway.gateway_from_settings:create_app_from_environment
   ```

The gateway listens on `http://127.0.0.1:8000`. `GET /healthz` answers 200 when it has
started. A settings file the gateway cannot use stops the start, with the entry named.

The gateway speaks plain HTTP. Put TLS in front of it before it is reachable from
another machine, because a gateway key is sent with every request.

## Send a request

A request is one JSON-RPC request in revision 2026-07-28 of MCP, with the caller's
gateway key in the `Authorization` header. The `MCP-Protocol-Version` and `Mcp-Method`
headers repeat what the body says. This one lists the caller's tools:

```sh
curl http://127.0.0.1:8000/mcp \
  -H "Authorization: Bearer <the gateway key of the caller>" \
  -H "Content-Type: application/json" \
  -H "Accept: application/json, text/event-stream" \
  -H "MCP-Protocol-Version: 2026-07-28" \
  -H "Mcp-Method: tools/list" \
  -d '{"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {"_meta": {
        "io.modelcontextprotocol/protocolVersion": "2026-07-28",
        "io.modelcontextprotocol/clientCapabilities": {}}}}'
```

A tool call names the tool as the gateway lists it, in the body and in the `Mcp-Name`
header:

```sh
curl http://127.0.0.1:8000/mcp \
  -H "Authorization: Bearer <the gateway key of the caller>" \
  -H "Content-Type: application/json" \
  -H "Accept: application/json, text/event-stream" \
  -H "MCP-Protocol-Version: 2026-07-28" \
  -H "Mcp-Method: tools/call" \
  -H "Mcp-Name: notes__search_notes" \
  -d '{"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {
        "name": "notes__search_notes", "arguments": {"query": "renewal"}, "_meta": {
        "io.modelcontextprotocol/protocolVersion": "2026-07-28",
        "io.modelcontextprotocol/clientCapabilities": {}}}}'
```

What each caller of the example gets back:

| Caller | The tools in its list | Its call of `notes__search_notes` for "renewal" |
|---|---|---|
| `support-agent` for alice | `glossary__look_up_term`, `notes__search_notes`, `notes__get_note` | Alice's note, "Renewal call with Northwind" |
| `support-agent` for bob | The same three tools | Bob's note, "Renewal call with Contoso" |
| `report-agent` | `glossary__look_up_term` | Status 400, "Unknown tool." |

The same agent calls the same tool for alice and for bob, and the notes server answers
each with that person's notes, because the gateway reaches it under that person's
credential. The caller without a grant on the notes gets the answer of a tool that does
not exist.

The gateway writes one JSON line per record to standard error. A call that reaches a
server has two records with the same `request_id`: `allowed`, written before the call
is sent, and one that says how the call ended.

```text
INFO:mcp_gateway.call_records:{"at": "2026-12-05T18:56:08Z", "request_id": "82c47f7052fa4ffb860d6fabd5ea5d2e", "agent": "support-agent", "person": "alice", "method": "tools/call", "server_name": "notes", "tool_name": "search_notes", "outcome": "allowed", "duration_ms": 0}
INFO:mcp_gateway.call_records:{"at": "2026-12-05T18:56:08Z", "request_id": "82c47f7052fa4ffb860d6fabd5ea5d2e", "agent": "support-agent", "person": "alice", "method": "tools/call", "server_name": "notes", "tool_name": "search_notes", "outcome": "ok", "duration_ms": 5}
```

A line carries the prefix `INFO:mcp_gateway.call_records:` unless the process sets its
own log format. `docs/spec/gateway.md` lists the headers, the answers, the outcomes and
the errors.

## Put your own server behind the gateway

The server must speak revision 2026-07-28 of MCP over Streamable HTTP.

1. Copy the example settings, and start an approved tools file that approves nothing:

   ```sh
   cp gateway.example.toml gateway.toml
   echo '{}' > approved_tools.json
   ```

2. In `gateway.toml`, set the server's name and URL, the caller, and the tools of the
   grant. In `.env`, set the caller's gateway key and the credential the gateway sends
   the server. If you rename a variable in `gateway.toml`, rename it in `.env` too.
3. Approve the tools the server lists now, as that caller sees them:

   ```sh
   uv run --env-file .env python -m mcp_gateway.approve_tools \
     --server your-server --agent your-agent --person your-person
   ```

   The command writes each tool's definition to `approved_tools.json` and prints which
   tools were added, changed and removed. Review the file like any other change. A
   tool the server adds or changes later is withheld until the command is run again
   and the gateway is started again, because the gateway reads the file at its start.
4. Start the gateway. It reads `./gateway.toml` unless `GATEWAY_CONFIG` names another
   file:

   ```sh
   uv run --env-file .env uvicorn --factory \
     mcp_gateway.gateway_from_settings:create_app_from_environment
   ```

## Swap points

A swap point is a part with one built implementation that someone starting from the
template is likely to replace. Each is a protocol in `mcp_gateway/swap_points.py`. To
swap one, write a class with the protocol's methods and name it in `build_gateway_parts`
in `mcp_gateway/gateway_from_settings.py`, the one function that builds every part.

| Protocol | What is built | File of the built implementation |
|---|---|---|
| `CallerDirectory` | Gateway keys read from the environment at startup | `mcp_gateway/parts_from_settings.py` |
| `AccessPolicy` | The grants in the settings file | `mcp_gateway/parts_from_settings.py` |
| `ServerCredentials` | The credential each grant names, read from the environment at startup | `mcp_gateway/parts_from_settings.py` |
| `ApprovedTools` | The approved tools file, read at startup | `mcp_gateway/parts_from_settings.py` |
| `ToolServer` | One client for a server that speaks MCP over Streamable HTTP | `mcp_gateway/http_tool_server.py` |
| `RateLimiter` | A token bucket per caller, in memory | `mcp_gateway/token_bucket_rate_limiter.py` |
| `CallRecorder` | One JSON log line per record | `mcp_gateway/logged_call_recorder.py` |
| `Clock` | The machine's clocks | `mcp_gateway/system_clock.py` |

What the template leaves out, such as sign-in through an identity provider and a
credential per person obtained with OAuth, is listed with where each would attach in
the ["Not built" table of `docs/SPEC.md`](docs/SPEC.md#not-built-and-where-each-attaches).

## At scale

The gateway runs as one process and keeps the rate limit and the tool list cache in its
memory, so the first break comes with a second copy, at any load: each copy gives a
caller its own rate limit, and each keeps its own tool lists. The breaks that follow, as
callers, servers, requests and copies grow, are listed in order with their fix and where
it attaches in
["At scale" in `docs/SPEC.md`](docs/SPEC.md#at-scale-what-breaks-first-and-where-the-fix-attaches).

## Change the template

`npm run check` runs the formatter check, the linter, the type checker, the secrets
scan and the tests. It needs Node.js and
[gitleaks](https://github.com/gitleaks/gitleaks) as well as uv. `AGENTS.md` says how to
work in the repo.

## Files

| File | What it holds |
|---|---|
| `gateway.example.toml` | The example settings file, for your own server |
| `.env.example` | The names of the keys and credentials read from the environment |
| `examples/` | The two example servers, their settings and their approved tools file |
| `AGENTS.md` | How to work in this repo |
| `docs/agents/START.md` | The steps an agent follows once to make the gateway your own |
| `docs/SPEC.md` | How the gateway works, what is built and what is not |
| `docs/spec/gateway.md` | The request path in detail: types, swap points, settings, errors, rules |
| `docs/DECISIONS.md` | What was chosen and what was turned down |
| `docs/TECH_STACK.md` | The main technology choices |
| `docs/work/test-with-an-outside-mcp-client.md` | The work in progress: one test in which the official MCP SDK's client speaks to the gateway |
| `CHANGELOG.md` | What changed in each version |
| `LICENSE` | The MIT license |
