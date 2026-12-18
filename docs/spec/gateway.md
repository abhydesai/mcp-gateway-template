# The gateway in detail

What `docs/SPEC.md` leaves out: the request and the response, the settings file, the
approved tools file, the types and swap points, how each step decides, the errors and
the rules.

## Request and response

`POST /mcp` takes one JSON-RPC request in revision 2026-07-28 of MCP and answers with one
JSON object. `GET` and `DELETE` on `/mcp` get 405.

| Part of the request | Rule |
|---|---|
| `Authorization` | `Bearer <gateway key>`, sent once. Any other form is refused like a missing key |
| `MCP-Protocol-Version` | `2026-07-28`, equal to the version in `params._meta` |
| `Mcp-Method` | Equal to `method` in the body |
| `Mcp-Name` | On `tools/call`, equal to `params.name` in the body, as plain text |
| `id` | A string or a whole number |
| `method` | `server/discover`, `tools/list` or `tools/call` |
| `params._meta` | Holds `io.modelcontextprotocol/protocolVersion` and `io.modelcontextprotocol/clientCapabilities` |
| `params.name` | On `tools/call`, a tool name as the gateway lists it |

An `MCP-Protocol-Version`, `Mcp-Method` or `Mcp-Name` header that is sent more than
once is read as its values joined with a comma, as HTTP reads it. The joined text
differs from the body, so the request is refused. An `Mcp-Name` header with more than
one value is refused on the other two methods too, where the name is not compared
with the body.

The specification lets a client send a name that is not plain ASCII in `Mcp-Name` in a
base64 form. The gateway does not read that form, because every tool name it serves is
plain ASCII. A body that holds several requests, or a request with no `id`, is refused.

The answers:

- `server/discover`: `supportedVersions` holds `2026-07-28`, and `capabilities` holds
  `tools` only. `cacheScope` is `public` and `ttlMs` is one hour, because the answer is
  the same for every caller. No server is reached.
- `tools/list`: every tool of the caller that is granted and approved, in one page. Each
  tool is as the server gave it, with its name changed to `<server>__<tool>`.
  `cacheScope` is `private` and `ttlMs` is 0, because the list depends on the caller.
- `tools/call`: the server's result as it came. A result with `isError` set is the
  tool's own failure and not the gateway's. A result with `resultType` of
  `input_required` asks the caller for more input, and the caller sends the call again
  with the answers.

`GET /healthz` answers 200 with the body `{"status": "ok"}`. It needs no key, reaches no
server and writes no record.

## Settings

`gateway.toml` holds no secrets. Each key and credential is read from the environment
variable that the file names. The path of the file comes from `GATEWAY_CONFIG` and
defaults to `./gateway.toml`.

The gateway is started with Uvicorn, which builds the app from the settings:

```sh
uv run uvicorn --factory mcp_gateway.gateway_from_settings:create_app_from_environment
```

```toml
approved_tools_file = "approved_tools.json"  # relative to this file

[rate_limit]
burst = 20          # requests a caller may send at once
per_second = 2.0    # requests given back to a caller each second

[[servers]]
name = "notes"      # lower-case letters, digits and "-"
url = "http://127.0.0.1:8101/mcp"
timeout_seconds = 30

[[servers]]
name = "glossary"
url = "http://127.0.0.1:8102/mcp"
timeout_seconds = 30

[[callers]]
agent = "support-agent"
acts_for = "alice"  # the person; left out for an agent that acts for nobody
key_env = "SUPPORT_AGENT_FOR_ALICE_GATEWAY_KEY"

# Named tools only, under alice's own credential on the notes server.
[[callers.grants]]
server = "notes"
tools = ["search_notes", "get_note"]
credential_env = "NOTES_TOKEN_ALICE"

# Every tool of the server.
[[callers.grants]]
server = "glossary"
credential_env = "GLOSSARY_READ_TOKEN"

[[callers]]
agent = "report-agent"
key_env = "REPORT_AGENT_GATEWAY_KEY"

[[callers.grants]]
server = "glossary"
credential_env = "GLOSSARY_READ_TOKEN"
```

The gateway does not start with a settings file it cannot use: a file that is missing,
cannot be read or is not valid TOML, a missing field, a field the gateway does not read, a
value of the wrong kind, a number that is not above zero, a server name with a character
outside the allowed ones, a repeated server name, two callers with the same agent and
person, a `url` that does not start with `http://` or `https://` and name a host, a `url`
that holds a user name or a password, a grant that names an unknown server, two grants of
one caller on the same server, a `tools` list that is empty, a missing or empty
environment variable, a key or credential with a space or a line break in it, two callers
with the same key, or an approved tools file it cannot use. The error names the file or
the entry.

A field the gateway does not read stops the start because a grant with no `tools` gives
every tool of its server, so a misspelled `tools` would widen the grant if it were
skipped.

A grant with no `credential_env` reaches the server with no `Authorization` header. A
caller with no grants is allowed, and gets an empty tool list.

## The approved tools file

A JSON file that holds, for each server, the definition of each approved tool as the
server listed it when it was approved:

```json
{
  "notes": {
    "search_notes": {
      "description": "Search the caller's notes by keyword.",
      "inputSchema": { "type": "object", "properties": { "query": { "type": "string" } } },
      "name": "search_notes"
    }
  }
}
```

The gateway does not start with an approved tools file it cannot use: a file that is
missing, cannot be read or is not valid JSON, a key repeated in one object, a server
whose entry is not an object, or a tool whose entry is not a definition with a `name`
equal to its key.

The command that writes it:

```sh
uv run python -m mcp_gateway.approve_tools --server notes --agent support-agent \
  --person alice
```

`--person` is left out for an agent that acts for nobody. The command reads the
settings file the gateway reads, so the approved tools file must already be there. A
file that holds `{}` approves nothing yet.

It reads the server's tool list with the credential of that caller's grant, prints which
tools are added, changed and removed against the file, and rewrites the server's part of
the file with every tool the server listed. The other servers' parts stay as they are.
The keys of every object are written in order, so a server that only reorders the keys
of a definition changes nothing in the file.

It writes nothing and ends with exit code 1 for a server the settings do not hold, a
caller with no grant on the server, a server that fails or does not answer in time, a
tool the server lists twice, and a tool whose gateway name is longer than 128
characters or holds a character other than a letter, a digit, `_`, `-` or `.`. The
change to the file is then reviewed and merged like any other, and the gateway reads it
at its next start.

## Types

All are frozen dataclasses.

```python
class Caller:
    agent: str
    person: str | None  # the person the agent acts for


class Server:
    name: str
    url: str
    timeout_seconds: float


class Grant:
    server_name: str
    tool_names: frozenset[str] | None  # None grants every tool of the server


class ToolName:
    server_name: str
    tool_name: str  # the name the server knows the tool by


class Tool:
    name: str  # the name the server knows the tool by
    definition: Mapping[str, object]  # the tool object as the server gave it


class ToolList:
    tools: tuple[Tool, ...]
    seconds_to_live: float  # from the server's `ttlMs`
    same_for_every_caller: bool  # the server's `cacheScope` is "public"


class ToolCallResult:
    body: Mapping[str, object]  # the result object as the server gave it
    kind: Literal["complete", "tool_error", "input_required"]


Outcome = Literal[
    "allowed",  # written before a call is sent
    "ok",
    "tool_error",
    "input_required",
    "invalid_request",
    "rate_limited",
    "unknown_method",
    "unknown_tool",
    "refused",  # no grant
    "not_approved",  # a new or changed definition
    "not_recorded",  # the `allowed` record could not be written, so the call was not sent
    "server_failed",
    "server_timeout",
    "server_error",  # the server answered the call with a JSON-RPC error
    "cancelled",  # the request was cancelled before it ended
    "gateway_failed",  # an error the gateway did not expect
]


class CallRecord:
    at: str  # the time of day in UTC, such as "2026-12-04T10:30:00Z"
    request_id: str  # made by the gateway; the same on both records of one call
    agent: str
    person: str  # "" for an agent that acts for nobody
    method: str  # the method the caller sent, or "" (refused by the request check)
    server_name: str  # "" unless the request called a tool on one of the servers
    tool_name: str  # the name the server knows the tool by, or ""
    outcome: Outcome
    duration_ms: int
```

## Swap points

Each is a `typing.Protocol` with one built implementation. The request handler depends
only on the protocols. One wiring function names the built implementations, so swapping
one is a change in that function. The handler trusts an implementation to do what its
protocol says: to return or raise an error, and to let a cancellation through. It does
not guard against one that does otherwise.

```python
class CallerDirectory(Protocol):
    async def find_caller(self, gateway_key: str) -> Caller | None: ...


class AccessPolicy(Protocol):
    async def grants_of(self, caller: Caller) -> tuple[Grant, ...]: ...
    async def may_call(self, caller: Caller, tool: ToolName) -> bool: ...


class ServerCredentials(Protocol):
    async def credential_for(self, caller: Caller, server_name: str) -> str | None: ...


class ApprovedTools(Protocol):
    async def approved_definition(
        self, tool: ToolName
    ) -> Mapping[str, object] | None: ...


class ToolServer(Protocol):
    @property
    def timeout_seconds(self) -> float: ...  # the server's time limit
    async def list_tools(self, credential: str | None) -> ToolList: ...
    async def call_tool(
        self,
        tool_name: str,
        params: Mapping[str, object],
        param_headers: Mapping[str, str],  # the caller's `Mcp-Param-` headers
        credential: str | None,
    ) -> ToolCallResult: ...


class RateLimiter(Protocol):
    async def allow(self, caller: Caller) -> bool: ...


class CallRecorder(Protocol):
    async def record(self, call: CallRecord) -> None: ...


class Clock(Protocol):
    def now(self) -> float: ...  # seconds that only count up
    def utc_now(self) -> datetime: ...  # the time of day
```

| Swap point | Built implementation |
|---|---|
| `CallerDirectory` | Keys read from the environment at startup, compared in constant time |
| `AccessPolicy` | The grants in the settings file |
| `ServerCredentials` | The credential each grant names, read from the environment at startup |
| `ApprovedTools` | The approved tools file, read at startup |
| `ToolServer` | One client for a server that speaks revision 2026-07-28 over Streamable HTTP, on `httpx` |
| `RateLimiter` | A token bucket per caller, in memory |
| `CallRecorder` | One JSON line per record through Python's logger `mcp_gateway.call_records`, at INFO |
| `Clock` | The machine's monotonic clock and its time of day |

The tests use a made-up tool server whose tools and results are fixed by a test and which
can be told to fail, a recorder that can be told to fail, and a clock a test can set.

## Functions

```python
def load_gateway_config(path: Path, environ: Mapping[str, str]) -> GatewayConfig: ...
def build_gateway_parts(
    config: GatewayConfig, http_client: httpx.AsyncClient
) -> GatewayParts: ...
def read_mcp_request(headers: Mapping[str, str], raw_body: bytes) -> McpRequest: ...
def gateway_tool_name(tool: ToolName) -> str: ...
def split_gateway_tool_name(name: str) -> ToolName | None: ...
async def approved_tools_of(
    parts: GatewayParts, caller: Caller, server_name: str
) -> tuple[Tool, ...]: ...
async def handle_mcp_request(
    parts: GatewayParts,
    gateway_key: str | None,
    headers: Mapping[str, str],
    raw_body: bytes,
) -> Mapping[str, object]: ...
def http_client_for_servers(
    transport: httpx.AsyncBaseTransport | None = None,
) -> httpx.AsyncClient: ...
def create_app(
    parts: GatewayParts, lifespan: Lifespan[Starlette] | None = None
) -> Starlette: ...
def create_app_from_environment() -> Starlette: ...
async def approve_tools(
    config: GatewayConfig,
    server_name: str,
    caller: Caller,
    file: Path,
    http_client: httpx.AsyncClient,
) -> ApprovalChanges: ...
```

`approve_tools` returns the names of the added, changed and removed tools, and the
command prints them. It reads the approved tools file again at the time of the write.
It raises `ApprovalError` for what it refuses, and a server that fails or does not
answer in time raises its own `GatewayError`. In both cases it writes nothing.

`GatewayParts` holds one `ToolServer` per server name, the tool list cache and one
implementation of each other swap point. The request handler takes the body as bytes and
reads it after it has found the caller, so an unknown key is refused before the body is
checked. `read_mcp_request` is also what the example servers read a request with.

`build_gateway_parts` is the wiring function. Every server is reached with the one
client of `http_client_for_servers`, which stores no cookies, so a cookie a server
sets on one caller's request is not sent with another caller's.
`create_app_from_environment` loads the settings, builds the parts and the app, and
closes the client when the app stops. It lets the loggers under `mcp_gateway` through
at INFO, the level of the records, and adds a handler to standard error when the
process has set up no logging of its own.

## How each step decides

- Callers. A caller is the pair of an agent and a person, and the person may be absent.
  The same agent acting for two people is two callers, each with its own key, grants and
  credentials. The gateway takes the caller from the key alone: nothing in the request's
  body, headers or `_meta` changes who the caller is.
- Tool names. The gateway's name for a tool is the server's name, two underscores, and
  the tool's own name. A server name holds no underscore, so a name splits at its first
  two underscores in one way only. Two underscores are used and not a dot because the
  Anthropic and OpenAI APIs refuse a dot in a tool name. A name that does not split, or
  whose server is not in the settings, is an unknown tool. Its record's outcome is
  `unknown_tool`, and the record names no server and no tool.
- Access. Nothing is granted by default. `tools/list` shows a caller only granted tools.
  `tools/call` checks the grant again, because a caller can send a name it was never
  shown. A call without a grant gets the answer an unknown tool gets, so a caller cannot
  learn which tools exist. Its record says `refused`, so the person reading the records
  can.
- Approval. A tool is served when the approved tools file holds a definition for it and
  the definition the server lists now is equal to it, compared as JSON values, so the
  order of an object's keys does not count. A tool that is missing from the file, or
  differs in any field, is left out of the list, and a call to it gets the answer an
  unknown tool gets, with the outcome `not_approved`. A call to a granted tool that
  the server does not list gets the same answer with the outcome `unknown_tool`, and
  its record names the server and the tool. When the server's list cannot be read for
  a call, the call is not sent and the caller gets the server's failure. Each time a
  server's list is fetched, the gateway logs every tool it withholds, with the server,
  the tool and whether it is new or changed. A grant and an approval are both needed.
- Credentials. The gateway sends a server the credential of the caller's grant on that
  server, as `Authorization: Bearer <credential>`. The caller's gateway key is never
  sent to a server, and a credential is never sent to a caller. Two callers with
  different credentials on one server see that server's data differently, by the
  server's own rules. A caller with no grant on a server has no credential for it, and
  the gateway does not fall back to another caller's. A call looks its credential up
  once, and uses it for the list read of the approval check and for the call.
- The tool list cache. A server's tool list is fetched with the caller's credential,
  each page followed to the end, and kept in memory for the lifetime the server gives,
  up to 60 seconds, counted from when the server returned it. A list the server marks
  as the same for every caller is kept once for the server. Any other list is kept for
  that caller only. A list of several pages lives as long as its page with the
  shortest lifetime, and is the same for every caller only when every page says so.
  A list with a page that has no lifetime or no scope is not kept and is for that
  caller only. A failed fetch is not kept. Two requests that miss the cache at the
  same moment both fetch, and the later list replaces the earlier, also when only
  one of the two is the same for every caller, or the later one has no lifetime. A
  list that is the same for every caller replaces the list kept for each caller of
  the server. The cache is per copy of the gateway. The approval check of a call reads the
  same copy, so a change on a server is seen within 60 seconds.
- The tool list. The servers a caller has grants on are read at the same time, each
  within the server's time limit. A server that fails or times out is left out and the
  failure is logged, so one broken server does not empty the list. A server the caller
  has no grant on is not reached. Tools are ordered by server name and then by the order
  the server gave.
- A call. The checks run in this order: the name, the grant, the approval, the allowed
  record. The gateway sends the caller's `params` as they came, with `name` changed to
  the tool's own name, and each `Mcp-Param-` header the caller sent, unchanged. A
  server refuses a call when such a header is missing or differs from the body, for a
  parameter its tool definition marks with `x-mcp-header`. The arguments are passed on
  unread, and so are the answers a caller sends after a result that asked for more
  input. A server that answers with a stream is read to its final response, and the
  notices before it are dropped. The result is returned unread, except for `isError`
  and `resultType`, which set the record's outcome.
- The time limit. The request handler holds each read of a server's tool list and
  each call to the server's `timeout_seconds`, which every `ToolServer` gives. The
  list read of a call's approval check and the call each get the full limit. A call
  that runs out of time gets 504 with the outcome `server_timeout`, after its
  `allowed` record. An error the server raises after the limit has passed counts as
  the timeout. A call whose list read runs out of time gets the same answer, is
  not sent and has no `allowed` record.
- Server failures. A timeout, a connection failure, a status of 401, 403, 429 or 5xx, or
  a reply the client cannot read is a failed server. A call is sent once: it is not
  retried, because a tool call may already have changed something. A redirect is not
  followed, so a credential goes to the server's URL in the settings and nowhere else.
  A stream that ends before its response is a failed server too. A JSON-RPC error the
  server answers a call with is passed back to the caller with the server's code and
  the gateway's own message, with the outcome `server_error`. A JSON-RPC error for a
  read of the tool list is a failed server, because the caller did not send that
  request.
- Rate limit. A caller's bucket starts full at `burst` and gains `per_second` requests
  for each second on the clock, up to `burst`. Every request with a known key that
  passes the request check takes one, also one that is then refused, such as a request
  for a method the gateway does not answer. A request the check refuses takes none.
- Records. A call that passes the checks writes a record with the outcome `allowed`
  before the call is sent. If that record cannot be written, the caller gets an error
  and the call is not sent, so no tool call happens without a trace. Every
  request to `POST /mcp` with a known key then ends in exactly one more record that says
  how it ended. For a call whose `allowed` record could not be written, it says
  `not_recorded`. If the last record cannot be written, the failure is logged and the
  caller still gets the response, because the call is already on record. The two records
  of one call share a `request_id`. A request with a missing or unknown key writes none.
  A request that ends in an error the gateway did not expect is recorded as
  `gateway_failed`. A request that is cancelled, for example because the caller hung
  up, is recorded as `cancelled`. If it was a call, its server may already have acted.
  The write of a last record is finished even if the request is cancelled during it,
  and that record stays the request's last one.
  A record never holds arguments, a result, a key or a credential. The built
  recorder writes to Python's logger and does not refuse a call when a line cannot
  be written: a handler reports its own failure, and the recorder catches the
  `OSError` of a log that cannot be opened or written and says so on standard
  error. A recorder that must not lose a record is another implementation of
  `CallRecorder`, which raises when its write fails.

## Errors

Every error body is a JSON-RPC error: `{"jsonrpc": "2.0", "id": ..., "error": {"code":
..., "message": "..."}}`. A message never holds a server's reply, a key, a credential or
a stack trace.

| Cause | Status | JSON-RPC `code` |
|---|---|---|
| Missing or unknown gateway key | 401 | -32600 |
| A body that is not valid JSON | 400 | -32700 |
| A body that is JSON and is not one JSON-RPC request | 400 | -32600 |
| `params` without the `_meta` fields, or a tool call without a name | 400 | -32602 |
| An `MCP-Protocol-Version` other than `2026-07-28` | 400 | -32022 |
| A header that is missing or disagrees with the body | 400 | -32020 |
| A method the gateway does not answer | 404 | -32601 |
| A tool that does not exist, has no grant or is not approved | 400 | -32602 |
| The caller is over its rate limit | 429 | -32603 |
| The allowed record could not be written | 503 | -32603 |
| The server timed out | 504 | -32603 |
| The server failed in any other way | 502 | -32603 |
| The server answered the call with a JSON-RPC error | 400 | The server's code |
| A path the gateway does not serve | 404 | -32601 |
| A method the path does not take | 405 | -32601 |
| An error the gateway did not expect | 500 | -32603 |

The `id` is the request's own when the gateway has read it, and `null` otherwise: for a
refused key, a body with no `id` the gateway can read, a path or a method the gateway
does not serve, and an error the gateway did not expect. A 401 carries `WWW-Authenticate:
Bearer`, and a 405 carries `Allow` with the methods the path takes. For a failed server
the message is the gateway's own fixed text and the error holds no `data`, whatever
the server client put in its error. For a server's JSON-RPC error the message is the
gateway's own too, and the server's message and `data` are not sent. A log line for
a failed list read, a record that could not be written or an error the gateway did
not expect holds the error's class and the lines of code it passed through, and not
the error's own text. A path
with a slash added, such as `/mcp/`, is a path the gateway does not serve, and the
caller is not redirected.

The error for an unsupported version also holds `data`, with the versions the gateway
supports and the one the caller asked for, as the specification gives it:
`{"supported": ["2026-07-28"], "requested": "..."}`.

These rows were checked against the published specification. It fixes the status and the
code for a wrong version, a header that is missing or disagrees, a missing `_meta` field
and an unknown method. It gives the code and no status for a body that is not valid
JSON, a body that is not a request and an unknown tool, and 400 is the gateway's choice
for them. It gives 401 for a missing or wrong token and no JSON-RPC body, so that code
is the gateway's choice, and so are the status and the code of the rate limit, the
record, the server failures, the status of a server's JSON-RPC error, a path or a
method the gateway does not serve, and an
error the gateway did not expect.

## The example servers

`examples/` holds two MCP servers for trying the gateway on one machine. They are never
deployed, and the gateway's package does not import them.

- `examples/notes_server.py`: notes in SQLite, each with an owner. It reads which
  credential belongs to which owner from the environment, and `search_notes` and
  `get_note` return only the rows of the owner whose credential called. A note of
  another owner is answered like a note that does not exist.
- `examples/glossary_server.py`: `look_up_term` over a fixed dictionary, the same for
  every credential it accepts.

Each server is a Starlette app that Uvicorn starts, the notes server on port 8101 and
the glossary server on port 8102. `examples/mcp_server_over_http.py` holds what both
share: `POST /mcp`, which answers `tools/list` and `tools/call` and gives 401 to a
credential the server does not know. The 401 carries `WWW-Authenticate: Bearer`, and
the error for a wrong protocol version holds the supported and the requested
versions. The notes are fixed and held in memory, so the example
leaves no file. A call a tool cannot answer, such as a note that
does not exist, is a result with `isError`.

`examples/gateway.toml` and `examples/approved_tools.json` put both servers behind the
gateway with three callers: one agent acting for each of two people, and one agent that
acts for nobody and is granted the glossary only. The approved tools file is as the
approval command writes it from the two servers.

The environment variables the example reads:

| Variable | Read by | Holds |
| --- | --- | --- |
| `SUPPORT_AGENT_FOR_ALICE_GATEWAY_KEY` | the gateway | the key of the agent acting for alice |
| `SUPPORT_AGENT_FOR_BOB_GATEWAY_KEY` | the gateway | the key of the agent acting for bob |
| `REPORT_AGENT_GATEWAY_KEY` | the gateway | the key of the agent that acts for nobody |
| `NOTES_TOKEN_ALICE` | the gateway and the notes server | the credential that owns alice's notes |
| `NOTES_TOKEN_BOB` | the gateway and the notes server | the credential that owns bob's notes |
| `GLOSSARY_READ_TOKEN` | the gateway and the glossary server | the one credential the glossary accepts |

## Rules

Each rule is one or more tests. The tests use made-up parts, `httpx.MockTransport` or
apps called in process, and no network.

1. A request with a missing or unknown key gets 401, whatever its body holds. It reaches
   no rate limiter and no server, and writes no record.
2. Every request to `POST /mcp` with a known key writes exactly one record that says how
   it ended. A call that reaches a server writes one `allowed` record before it, with
   the same `request_id`.
3. Every record of a caller that acts for a person holds both the agent and the person.
4. A caller with no grants gets an empty tool list, and every call it sends is refused.
5. `tools/list` returns exactly the caller's tools that are granted and approved: no
   tool of a server with no grant, and no tool outside a grant's named tools.
6. Two callers with different grants get different lists from the same servers. The
   same agent acting for two people is two callers.
7. A call to a tool the caller has no grant for reaches no server. Its response is equal
   to the response for a tool that does not exist, and its record's outcome is
   `refused`.
8. A tool that is missing from the approved tools file, or whose definition differs from
   it in any field, is not listed and cannot be called. Its call gets the response of a
   tool that does not exist, and its record's outcome is `not_approved`. The other tools
   of the server are still served. A call to a granted tool the server does not list
   gets the same response, with the outcome `unknown_tool`. When the server's list
   cannot be read, the call is not sent and gets the server's failure.
9. A granted, approved call reaches the one server its name gives, with the tool's own
   name and the caller's other `params` unchanged.
10. Each server request carries the credential of that caller's grant on that server. No
    server receives a gateway key or another caller's credential.
11. No key or credential appears in a response, a log line or the printed form of the
    settings.
12. No record holds arguments or a result.
13. Every gateway tool name splits back into the server and the tool it was made from.
14. When the `allowed` record cannot be written, the caller gets 503 and the call is
    not sent. The outcome of the request's last record is `not_recorded`.
15. When the last record of a request cannot be written, the caller still gets the
    response.
16. A result with `isError` set is returned as it came, with the outcome `tool_error`. A
    result that asks for more input is returned as it came, with the outcome
    `input_required`, and the call sent again with the answers passes every check again.
17. A tool call is sent to its server at most once.
18. When one server fails during `tools/list`, the caller still gets the other servers'
    tools.
19. Within its lifetime a server's tool list is fetched once. A list that is not the
    same for every caller is not served to another caller. After its lifetime it is
    fetched again.
20. A server that does not answer within its `timeout_seconds` counts as timed out, and
    the caller gets 504.
21. A rate-limited request gets 429 and reaches no server. One caller's requests do not
    use another caller's bucket.
22. A request whose `MCP-Protocol-Version`, `Mcp-Method` or `Mcp-Name` header is missing
    or disagrees with its body gets 400 and reaches no server.
23. A method other than the three the gateway answers gets 404 and reaches no server.
24. A settings file or an approved tools file the gateway cannot use stops the start,
    with the entry named.
25. The request handler runs with a test's own implementation of every swap point.
26. `GET /healthz` without a key gets 200, and writes no record.
27. The approval command writes the definitions a server lists, reports the added,
    changed and removed tools, and refuses a tool whose gateway name is too long or
    holds a character that is not allowed. When it refuses, the file is as it was.
28. Through the gateway and the example servers, two callers who act for different
    people call the same notes tool and each get only their own notes, and the caller
    granted the glossary only cannot list or call a notes tool.

## What was checked against the specification

The gateway is written against the published specification of revision 2026-07-28,
with no MCP SDK. These points were read there while the gateway was built.

Checked on 2026-12-04:

- Every result holds `resultType`, which is `complete` or `input_required`. A result
  with no `resultType` counts as `complete`.
- The `server/discover` result holds `resultType`, `supportedVersions`, `capabilities`,
  `ttlMs` and `cacheScope`, and may hold `instructions`. The server's name and version
  go in `_meta` under `io.modelcontextprotocol/serverInfo`. The gateway does not send
  them yet.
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
- A client should send its name and version in `_meta` under
  `io.modelcontextprotocol/clientInfo`. The server client does not send them yet.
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

Checked on 2026-12-17, by a test:

- `tests/test_outside_mcp_client.py` runs the client of the official Python MCP SDK,
  `mcp` 2.3.0, against the gateway over the two example servers. The client asks
  `server/discover`, settles on revision 2026-07-28, lists the tools and calls one,
  and reads each answer. The SDK is a development dependency, and the gateway's
  package holds none of it.
