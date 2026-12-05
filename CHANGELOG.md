# Changelog

What changed in each version of the template, for someone who started from an earlier
one. Add an entry when a change is one a user of the template would notice.

A version is named by its date and is a git tag of the same name. A second version on
the same day adds a number, as in `2026-12-04.1`.

## Unreleased

- The spec is written.
- The types, the errors, the settings loader and the loader of the approved tools file
  are built. The gateway does not answer a request yet.
- The function that reads and checks an MCP request is built.
- The swap points and the request handler are built. The handler answers
  `server/discover`, refuses any method the gateway does not answer and writes one
  record per request with a known key. `tools/list` and `tools/call` are not built yet.
- Tool names and `tools/call` are built in the request handler. A call is checked
  against the caller's grants, recorded as allowed and sent once to its server under
  the credential of the caller's grant. The approval check is not built yet, so a
  granted call is sent without it.
- A request that is cancelled writes a last record with the outcome `cancelled`.
  The write of a last record is finished even if the request is cancelled during it.
- `tools/list` is built in the request handler, with the tool list cache. A tool is
  listed, and a call to it is sent, only when its definition on the server equals the
  approved one.
- The rate limiter is built: a token bucket per caller, in memory. A call and a read
  of a server's tool list are each held to the server's `timeout_seconds`, and a call
  that runs out of time gets 504.
- The HTTP app is built on Starlette: `POST /mcp`, `GET /healthz` and one JSON-RPC
  error body for every refused or failed request. An error the gateway did not expect
  gets 500. The app is built from parts handed to it, and nothing starts it yet.
- A request that sends its `MCP-Protocol-Version`, `Mcp-Method` or `Mcp-Name` header
  more than once is refused with 400. `POST /mcp/` gets the 404 of a path the gateway
  does not serve, and no redirect.
- The server client is built on `httpx`. It reads a plain reply and a streamed one
  and follows the pages of a tool list. A JSON-RPC error a server answers a call with
  reaches the caller as 400 with the server's code and the gateway's own message.
  `httpx` is now a dependency of the package.
- The log lines for a failed list read and for an error the gateway did not expect
  no longer hold the error's own text.
- A tool list from a server is kept only when the server gives both `ttlMs` and
  `cacheScope`. An event stream may start with a byte order mark. An `Mcp-Name`
  header with more than one value is refused on every method. The log lines for a
  record that could not be written no longer hold the error's own text.
- The gateway can be started. The built implementation of every swap point exists,
  and `create_app_from_environment` builds the app from the settings file that
  `GATEWAY_CONFIG` names. Each record is one JSON line on the logger
  `mcp_gateway.call_records`. Uvicorn is now a dependency of the package.
- The built recorder no longer refuses a call when its log file cannot be opened or
  written. The client for the servers is closed also when the app stops with an
  error.
- The approval command is built: `uv run python -m mcp_gateway.approve_tools --server
  <name> --agent <agent> --person <person>` writes the tools a server lists now as
  the server's part of the approved tools file, and prints which were added, changed
  and removed.
- `ai-code-review` runs on each pull request into `main` from a branch of the repo, from
  `.github/workflows/review-pull-requests.yaml`. It needs `OPENROUTER_API_KEY` and
  `ANTHROPIC_API_KEY` in the repo's Actions secrets.
- The approval command reads the approved tools file at the time of the write, so two
  servers approved in a row both keep their part.
- The two example servers are built, in `examples/`: a notes server whose notes each
  have an owner, and a glossary server that is the same for every caller.
  `examples/gateway.toml` and `examples/approved_tools.json` put both behind the
  gateway with three callers.
- An example server's 401 carries `WWW-Authenticate: Bearer`, and its answer to a
  wrong protocol version names the supported and the requested versions.
- The README says how to run the example, send a request and put your own server
  behind the gateway. `gateway.example.toml` and `.env.example` are the files to copy
  and start from.
- `docs/agents/START.md` holds the steps an agent follows once to make a gateway
  started from the template the person's own. The README's "Make it your own" section
  says how to begin.
