# Spec

How the whole app works. Update it in the same change that alters how the app works.

## Keeping this file short

This file stays an overview that can be read in one sitting. When a section grows past
about a page, move its detail to `docs/spec/<area>.md` and leave here a short summary with
a link to that file. A reader starts here and opens only the area files the task needs.

## What the app does

`mcp-gateway-template` is a small HTTP service that stands between a company's agents and
its MCP servers. MCP, the Model Context Protocol, is how an agent lists and calls tools
that a server offers. An agent connects to the gateway as if it were one MCP server. The
gateway shows the agent the tools it has been granted, from every server behind it, and
sends each tool call to the server that owns the tool, under a credential chosen for that
caller.

The gateway exists to control access. It decides which caller may see and call which
tools. It serves only tools whose definitions a person has approved. It decides under
which identity a call reaches a server, so that the server's own permissions decide which
data the caller gets. And it records every call before the call is made.

The gateway controls access only when each server refuses calls that do not come
through it. An agent that reaches a server directly, and is accepted there, passes no
grant, no approval and no record.

The project is a template. Someone starts from it and changes it for their own use, so it
builds little, puts each part that differs between uses behind a swap point, and lists
what it leaves out and where each would attach.

## What is built

Update this section in the change that builds a part.

Built:

- The types and the errors, in `mcp_gateway/gateway_types.py` and
  `mcp_gateway/gateway_errors.py`.
- The settings loader, in `mcp_gateway/gateway_settings.py`, and the loader of the
  approved tools file, in `mcp_gateway/approved_tools_file.py`. Both refuse a file the
  gateway cannot use.
- Reading an MCP request, in `mcp_gateway/read_mcp_request.py`: the JSON-RPC body, the
  protocol version and the headers checked against the body.
- The swap points, in `mcp_gateway/swap_points.py`, as protocols. Each has its built
  implementation.
- The request handler, in `mcp_gateway/handle_mcp_request.py`: the key, the request
  check, the rate limit, the method choice, the `server/discover` answer and the last
  record. It runs in the tests on made-up parts.
- Tool names, in `mcp_gateway/gateway_tool_names.py`: making a gateway name and
  splitting one into its server and its tool.
- `tools/call` in the request handler: the name, the access check, the approval
  check, the credential, the `allowed` record, the one call to the server and the
  result returned as it came.
- The tool list cache, in `mcp_gateway/tool_list_cache.py`, and the approved tools of
  a server, in `mcp_gateway/approved_tool_lists.py`.
- `tools/list` in the request handler: the caller's granted and approved tools from
  every server it has a grant on, as one page.
- The rate limiter, in `mcp_gateway/token_bucket_rate_limiter.py`: a token bucket per
  caller, in memory.
- The time limit per server, in `mcp_gateway/server_time_limit.py`, on each call and
  on each read of a server's tool list.
- The HTTP app, in `mcp_gateway/create_app.py`: `POST /mcp`, `GET /healthz` and the
  error bodies. It is built from parts that are handed to it, and runs in the tests on
  made-up parts.
- The server client, in `mcp_gateway/http_tool_server.py`: the built `ToolServer`, on
  `httpx`. It sends a list read and a call as one POST each, reads a plain reply and
  a streamed one, follows the pages of a list and raises an error for each server
  failure. It runs in the tests on a made-up transport.
- The callers, the grants, the credentials and the approved tools as the settings
  give them, in `mcp_gateway/parts_from_settings.py`, the recorder, in
  `mcp_gateway/logged_call_recorder.py`, and the clock, in
  `mcp_gateway/system_clock.py`.
- The wiring, in `mcp_gateway/gateway_from_settings.py`: `build_gateway_parts` names
  the built implementation of each swap point, and `create_app_from_environment`
  builds the app from the settings file, for Uvicorn to start.
- The approval command, in `mcp_gateway/approve_tools.py`: it reads one server's tool
  list as one caller sees it and writes it as the server's part of the approved tools
  file.
- The two example servers, in `examples/notes_server.py` and
  `examples/glossary_server.py`, with `examples/gateway.toml` and
  `examples/approved_tools.json`, which put both behind the gateway.
- The files a user copies to start: `gateway.example.toml`, the settings for one
  server and one caller of their own, and `.env.example`, the names of the variables
  that file and the example read.
- A test with a client from outside the repo, in `tests/test_outside_mcp_client.py`:
  the client of the official Python MCP SDK lists the tools and calls one through the
  gateway over the two example servers.

The whole spec is built. The README says how to run the example and how to put a
server behind the gateway.

## How it works

![The path of one tool call through the gateway](images/architecture.svg)

- A caller is an agent and, optionally, the person it acts for. Each caller has its own
  gateway key. A person who uses a tool directly is a caller too: the program they use
  is the agent, acting for them.
- A server is an MCP server listed in the settings file.
- A grant gives one caller either every tool of a server or named tools on it, and names
  the credential the gateway uses on that server for that caller.
- An approved tool is one whose definition, as the server lists it now, equals the copy
  in the approved tools file. A person approves a definition by running a command that
  rewrites the file, and the change is reviewed like any other.

The gateway speaks revision 2026-07-28 of MCP over Streamable HTTP. In that revision
every request stands alone: there is no handshake and no session, so the gateway keeps no
state between requests beyond a short-lived copy of each server's tool list.

One request to `POST /mcp` takes this path:

1. Callers. The gateway key in the `Authorization` header is looked up. An unknown key
   is refused, and nothing further runs.
2. The request is checked: the protocol version, the headers that repeat the method and
   the tool name, and the JSON-RPC body. A request whose headers and body disagree is
   refused.
3. Rate limit. Each caller has a token bucket that counts requests. A caller over its
   limit is refused, and no server is reached.
4. Method. The gateway answers three methods and refuses any other:
   - `server/discover` is answered by the gateway itself.
   - `tools/list` reads the tool list of each server the caller has a grant on, keeps
     the tools that are both granted and approved, and returns them as one list. Each
     name is prefixed with its server's name, as in `github__create_issue`. A server
     that fails is left out of the list.
   - `tools/call` takes the steps below.
5. Record. One record is written with the caller, the method, the server, the tool, how
   the request ended and how long it took.

A `tools/call` takes these steps inside step 4:

1. The tool name is split into the server and the tool. The split is made before
   the rate limit, so that the record of a rate-limited call names its server and
   tool. A name that does not split is refused here, after the rate limit.
2. Access. The caller's grants are checked. A call without a grant is refused with the
   same answer as a tool that does not exist.
3. Approval. The tool's definition on the server is compared with the approved copy. A
   tool that is new or changed is refused with the same answer.
4. A record that the call was allowed is written. If the recorder says it cannot be
   written, the call is refused and is not sent. The built recorder writes to the log
   and does not say so, so it refuses no call. A recorder that must not lose a record
   is swapped in.
5. The call is sent to the server once, with the credential the grant names, within the
   server's time limit.
6. The result is returned as it came. This includes a tool's own failure, and a result
   that asks the caller for more input.

`GET /healthz` answers 200 without a key. It takes none of the steps above.

The types, the swap points, the settings file, the errors and the rules are in
`docs/spec/gateway.md`.

## Features

| Feature | Kind |
|---|---|
| `POST /mcp` for `server/discover`, `tools/list` and `tools/call`, answered as one JSON object | Core |
| A gateway key per caller, where a caller is an agent and optionally the person it acts for | Core |
| Servers listed in the settings file and reached over Streamable HTTP | Core |
| Grants per caller: a whole server or named tools, with nothing granted by default | Core |
| A grant is checked on the tool list and again on every call | Core |
| A credential per caller and server, so the server decides which data the caller gets | Core |
| Approved tool definitions: a new or changed tool is withheld until a person approves it | Core |
| A command that writes the approved tools file from a server's tool list | Core |
| One merged tool list, each name prefixed with its server's name | Core |
| A record that a call was allowed, written before the call is sent | Core |
| A record for every request with a known key, written as one JSON log line | Core |
| One error shape, with server failures mapped to fixed statuses | Core |
| Two example MCP servers, one with rows that belong to an owner | Core |
| A copy of each server's tool list kept in memory for the lifetime the server gives | Extra |
| A rate limit per caller | Extra |
| A time limit per server | Extra |
| `GET /healthz`, which answers 200 without a key | Extra |

## Not built, and where each attaches

| Feature | Where it attaches |
|---|---|
| Sign-in through a company identity provider | A new implementation of `CallerDirectory` that checks a signed token |
| A credential per person, obtained with OAuth, for a service such as GitHub | A new implementation of `ServerCredentials` over a token store |
| A token the gateway signs for each call, which names the caller | A new implementation of `ServerCredentials`, and a route that serves the public key |
| Grants by role or group, or from a policy service | A new implementation of `AccessPolicy` |
| Rules on a call's arguments, such as one repository only | A second method on `AccessPolicy`, called before the call is sent |
| Approval by a person before a risky call | In the request handler, between the approval check and the allowed record |
| A registry of servers and approvals with its own review screen | A new implementation of `ApprovedTools`, and where the settings are loaded |
| Checks on results, such as redaction or a search for injected instructions | In the request handler, after the server call |
| Limits on which tool combinations one caller may hold | Where the settings are loaded, as a check on each caller's grants |
| A tool that searches the tool list, for callers with many tools | A tool the gateway answers itself, beside the merged list |
| Resources, prompts and other MCP methods | A new method on `ToolServer`, and a branch where the method is chosen |
| Change notices, progress notices and tasks | A streamed answer from the endpoint, and a second way of reading on `ToolServer` |
| Servers run as local processes | A new implementation of `ToolServer` |
| Callers and servers on an older revision of MCP | The endpoint, and a second implementation of `ToolServer` |
| A cache of results for tools the settings name as read-only, with a lifetime | Around the server call in the request handler, with the caller, the tool and the arguments in the key |
| Retries, and a circuit breaker that skips a failing server | Around the server call in the request handler |
| A rate limit per server or per tool, or shared by several copies | A new implementation of `RateLimiter` |
| A tool list cache shared by several copies | The tool list cache, over a shared store |
| Records that can be queried, and records that hold arguments or results | A new implementation of `CallRecorder` |
| Metrics and tracing | Middleware where the app is created |
| Settings and approvals reloaded without a restart | Where the settings are loaded at startup |
| The gateway's name and version, as `clientInfo` on a request to a server and `serverInfo` in the `server/discover` answer | The server client and the `server/discover` answer, once the package's version can be read at run time |
| A container, TLS and deployment | Outside the package, around the command that starts the server |

## At scale: what breaks first, and where the fix attaches

The gateway runs as one process. It holds the rate limit's buckets, one per caller, and
the tool list cache, which keeps each server's tool list for the lifetime the server
gives, in that process's memory. It reads the callers, grants, credentials, servers and
approved tools once, at startup. Each row below is a break that comes with growth, in the
order it comes, and the fix in this design.

| What breaks | What grows | The sign | The fix | Where it attaches |
|---|---|---|---|---|
| A caller's rate limit is multiplied by the number of copies | A second copy of the gateway, or a second Uvicorn worker | A caller gets up to `burst` requests at once from each copy before a 429 `rate_limited`, and its records show more requests per second than `per_second` | One bucket per caller in a store every copy shares, updated in one step | A new implementation of `RateLimiter`. An error from `allow` ends the request as 500 `gateway_failed`, so the new one decides what a request gets when its store is down |
| The tool list cache splits by copy | Copies | Each server's tool list reads rise with the number of copies. After a server changes a tool, a copy that still holds the older list serves it, while another withholds it as `not_approved` | The cache over a store every copy shares, still kept per caller for a list that is not the same for every caller | `ToolListCache`, which is not a swap point. Its `get` and `put` are not async, so a shared store changes them and their callers in `approved_tool_lists.py` |
| A server that does not answer holds requests for its time limit | Requests per second to a server while it does not answer | Each `tools/list` waits that server's `timeout_seconds` and logs that its tool list could not be read, because a failed read is not kept. A call waits up to twice the limit, once for the list read of its approval check and once for the call, then gets 504 `server_timeout` | A circuit breaker that skips a server that keeps failing. With several copies, each learns of the failure on its own unless the breaker's state is shared | Around the server call in the request handler and the list read in `_fetch_and_keep`. Both go through `answer_in_time` |
| List reads on a server grow with requests | Requests per second, and callers on a server whose list is kept per caller or not kept at all | The server's tool list reads rise with the gateway's requests. A list without `ttlMs` or `cacheScope` is not kept, so each list and each call reads it again | Servers that send `ttlMs`, and `cacheScope` `public` where the list is the same for every caller | The servers' own tool list answers. `HttpToolServer` already reads both fields, so the gateway does not change |
| The total load on one server has no limit | Callers granted on one server, each within its own limit | 502 `server_failed` rises on that server as callers are added, while `rate_limited` stays flat. A server's 429 counts as a failed server | A limit per server or per tool, beside the limit per caller | A new implementation of `RateLimiter`, and a change to the protocol: `allow` receives only the caller. The handler has already split the tool name when it calls `allow` |
| Calls to servers wait for a connection | Calls open at once in one copy, to every server together: requests per second times the time a server takes to answer | 504 `server_timeout` at peak from servers that answer quickly when called. A slow server holds connections the others need. The wait for a connection counts inside the server's time limit | Set the client's connection limit to the calls a copy is expected to hold open, or give each server its own client. httpx's default is 100 connections | `http_client_for_servers`, which makes the one client every server is reached with, and `build_gateway_parts` for a client per server |
| Call records can no longer be read as a whole | Copies, and requests per second. Each call writes two records | A question about one caller's calls means joining the log lines of every copy. A line the log cannot write is lost, and the call still goes through | A recorder over a store that can be queried, which raises when its write fails | A new implementation of `CallRecorder`. The handler already refuses a call with 503 `not_recorded` when its `allowed` record cannot be written, so every call is refused while the store is down |
| Adding a caller or rotating a key means restarting every copy, and each key is compared with every caller's key | Callers, key rotations and copies. Each caller is an entry in the settings, with a key variable and a credential variable per grant | A new or rotated key gets 401 on any copy not yet restarted. A restart also empties that copy's tool list cache and rate limit buckets | A caller directory that checks a signed token from the company's identity provider, grants by role or group, and credentials from a token store | New implementations of `CallerDirectory`, `AccessPolicy` and `ServerCredentials` |
| A change to a server or an approved tool means restarting every copy | Servers, changes to their tools, and copies | A newly approved definition is still withheld as `not_approved` on a copy not yet restarted, and copies on different settings give a caller different tool lists | Settings and approvals reloaded without a restart | Where the settings are loaded at startup: `load_gateway_config`, which also reads the approved tools file, called from `create_app_from_environment`. The parts are built once, in `build_gateway_parts` |
| The one-page tool list grows with every tool a caller holds | Tools per caller | The size of the `tools/list` answer and its `duration_ms` grow, each definition is compared with its approved copy on every `tools/list`, and an agent hands every definition to its model | A tool the gateway answers itself that searches the caller's tools | The request handler, beside the merged list in `_list_tools` |

The first two rows arrive together, with the second copy, at any load. The fixes that
change code around the swap points, rather than being a new implementation of one, are
the shared tool list cache, the circuit breaker, the limit per server, which also changes
the `RateLimiter` protocol, the connection limit, the reload and the search tool. The list
reads are fixed on the servers.

## Areas

- Gateway: the request path in detail. `docs/spec/gateway.md`.
