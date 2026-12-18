# Decisions

A dated log of decisions about this repo: what was chosen, and what was turned down or not
built.

## Keeping this log

- Add an entry when the user decides for or against something that someone might later
  question or redo, for example a feature that was considered and not built. Leave out
  routine implementation detail.
- Add new entries at the end. Don't edit old entries. To reverse a decision, add a new
  entry that names the one it replaces.
- Before proposing a new approach or feature, search this file for an earlier decision on
  it.
- When this file gets long, move the older entries to `docs/decisions/` and link to them
  from here.

## Entry format

```markdown
### YYYY-MM-DD: the decision in one sentence

- Why: the reason, in a sentence or two.
- Rejected or not built: what was turned down, and why.
```

## Log

### 2026-12-04: a caller is an agent and, optionally, the person it acts for

- Why: a record must say who made a call and for whom. Grants and credentials are looked
  up by the pair, so the same agent can act for two people with different rights.
- Rejected or not built: a caller that is an agent only, which is smaller and cannot say
  for whom a call was made.

### 2026-12-04: the gateway sends a server a stored credential chosen for the caller

- Why: each grant names the credential for that caller on that server, so the server's
  own permissions decide which data the caller gets. It works with a server as it is
  today, for example with a token per agent on a GitHub server.
- Rejected or not built: a token the gateway signs for each call, and one credential per
  server with the caller's scope sent beside it. Both need every server to be built to
  trust the gateway. Each attaches at `ServerCredentials`.

### 2026-12-04: only tools with an approved definition are served

- Why: a tool's description is text a model reads, and a server can change it after it
  was connected. A grant is by tool name and does not notice. The approved definitions
  are a file a command writes, so a change is reviewed as a diff of the full text.
- Rejected or not built: serving whatever a granted server lists; a fingerprint of each
  definition in place of the full text, which hides the change from the reviewer; a
  registry service with its own review screen.

### 2026-12-04: two example MCP servers ship with the template

- Why: with a notes server whose rows belong to an owner and a glossary server that is
  the same for everyone, someone can run the template on one machine and see two callers
  get different tools and different rows.
- Rejected or not built: the gateway alone, tried by hand against a real server, which
  leaves data access described and not shown.

### 2026-12-04: a record that a call was allowed is written before the call is sent

- Why: the records are how someone later says who did what. If the record cannot be
  written the call is refused, so no tool call happens without a trace.
- Rejected or not built: one record after the call, with an error to the caller when it
  cannot be written, which leaves an action that ran with no record; logging the failure
  and returning the result, which lets calls go unrecorded.

### 2026-12-04: a tool's gateway name joins the server and the tool with two underscores

- Why: the Anthropic and OpenAI APIs accept only letters, digits, `_` and `-` in a tool
  name, so a name with a dot is refused when an agent hands the gateway's tool list to a
  model as it is. A server name holds no underscore, so a name splits in one way only.
- Rejected or not built: a dot, which the MCP specification allows.

### 2026-12-04: the gateway speaks revision 2026-07-28 of MCP and no earlier one

- Why: in that revision every request stands alone, so the gateway keeps no sessions and
  any copy can answer any request. It also repeats the method and the tool name in
  headers, which is what a gateway routes on.
- Rejected or not built: also answering callers and reaching servers on an older
  revision, which brings back the handshake and the session.

### 2026-12-04: the protocol is written by hand, with no MCP SDK

- Why: the gateway answers three methods and sends two, each one POST. The wire format
  stays visible to a reader of the template, and the gateway controls every header and
  body it sends.
- Rejected or not built: the official Python SDK.

### 2026-12-04: Starlette for the HTTP service

- Why: the gateway has one endpoint, and its body is read as bytes after the key and the
  headers are checked. It needs no request models and no generated API description.
- Rejected or not built: FastAPI.

### 2026-12-04: a caller proves who it is with a fixed gateway key

- Why: the template then runs with no identity provider. `CallerDirectory` is the swap
  point for a signed token from one.
- Rejected or not built: checking a signed token against an identity provider's keys in
  the built version.

### 2026-12-04: a grant names a whole server or exact tools, with no grant by default

- Why: a grant can be read without knowing any matching rules, and a new server or tool
  is available to nobody until someone grants it.
- Rejected or not built: name patterns, and grants by role or group. `AccessPolicy` is
  the swap point for them.

### 2026-12-04: a refused call is answered like a call to an unknown tool

- Why: a caller cannot then learn which tools exist that it may not use. The record
  holds the real reason.
- Rejected or not built: an answer of its own for a refused call.

### 2026-12-04: the caller gets one JSON object, and nothing is streamed

- Why: a call still completes, and streaming is the larger half of the transport. A
  stream from a server is read to its final response.
- Rejected or not built: passing a server's stream through to the caller, and change
  notices from servers.

### 2026-12-04: a tool result is returned unread

- Why: a label on a result is not a defence against instructions inside it, and
  rewriting a result can break it. The gateway reads only whether the tool failed and
  whether it asks for more input.
- Rejected or not built: marking results as untrusted, and passing on only short text.

### 2026-12-04: a server's request for more input is passed to the caller

- Why: the caller sends the call again with the answers, and that call passes every
  check again, so the gateway keeps no state for it.
- Rejected or not built: counting such a result as a failed server.

### 2026-12-04: a gateway failure on a call is an HTTP status with a JSON-RPC error

- Why: a rate limit, a time limit and a broken server are failures of the gateway or the
  server, not of the tool, and the status says which.
- Rejected or not built: returning them as a tool result with `isError`, which a model
  reads but which hides the cause from the caller's own code.

### 2026-12-04: the gateway's tool list is one page

- Why: the list is already cut to the caller's granted and approved tools.
- Rejected or not built: pages with a cursor.

### 2026-12-04: a tool call is sent once and its result is not cached

- Why: a tool call may change something, so a second attempt or a stored answer can be
  wrong. Only a server's tool list is kept, for the lifetime the server gives.
- Rejected or not built: retries, and a cache of results for read-only tools.

### 2026-12-04: the template keeps a `CHANGELOG.md`, and a version is named by its date

- Why: people start their own gateways from a version of it and need to see what
  changed since. A version only has to say when it was cut.
- Rejected or not built: the git log as the only record, and semantic versions.

### 2026-12-04: the first version is cut when the whole spec is built

- Why: a version is a point someone starts their own gateway from, and before the last
  build step the gateway is not complete.
- Rejected or not built: a version at each merged pull request.

### 2026-12-04: each stage of the build is reviewed and merged on its own

- Why: `main` gets the checks and the CI early, each review reads a small change, and a
  defect is found before later steps are built on it.
- Rejected or not built: one review and one pull request after the last build step.

### 2026-12-04: `ai-code-review` runs from a workflow on each pull request into `main`

- Why: each stage's pull request is reviewed without a run started by hand, and the
  result is on the pull request as a review and a status. A draft and a pull request
  from a fork are skipped.
- Rejected or not built: only the run by hand from a local checkout. It stays available
  for a change whose pull request is not open yet.

### 2026-12-04: a request the request check refuses takes nothing from the rate limit

- Why: the check runs before the rate limit, so a rate-limited answer can repeat the
  request's `id`, and a malformed request costs the gateway little.
- Rejected or not built: taking one from the limit for every request with a known key,
  which also slows a caller that sends many malformed requests.

### 2026-12-04: the gateway passes a caller's `Mcp-Param-` headers on to the server

- Why: a server can mark a tool parameter with `x-mcp-header`, and it then refuses a
  call whose `Mcp-Param-<name>` header is missing or differs from the body. The tool
  list keeps each definition as the server gave it, so a caller that follows the
  specification already sends these headers. Passing them on unchanged leaves the
  arguments unread, and the server still checks each header against the body.
- Rejected or not built: making the headers in the gateway from the call's arguments
  and the approved definition, which reads the arguments and needs the specification's
  encoding rules. A caller that leaves the headers out gets the server's refusal.

### 2026-12-04: a call whose `allowed` record cannot be written ends as `not_recorded`

- Why: the caller gets 503 and the call is not sent, and the request's last record
  needs an outcome that says so. The recorder may work again by the time the last
  record is written.
- Rejected or not built: `gateway_failed`, which is the outcome for an error the gateway
  did not expect. This failure has its own row in the errors table.

### 2026-12-04: a cancelled request writes a last record with the outcome `cancelled`

- Why: a tool call that is cancelled while its server answers may already have changed
  something, so the `allowed` record should not be the only trace of it.
- Rejected or not built: writing no last record for a cancelled request.

### 2026-12-04: a call whose server's tool list cannot be read gets the server's failure

- Why: the approval check needs the list, so without it the call is not sent. The
  caller holds a grant on the tool, so 502 or 504 tells it nothing it may not know,
  and its own code can tell a broken server from a withheld tool.
- Rejected or not built: the answer of an unknown tool, which hides the cause; and
  sending the call without the check.

### 2026-12-04: a call to a granted tool its server does not list is an `unknown_tool`

- Why: `not_approved` then means only that the server lists the tool with a new or
  changed definition, which is what a person can act on with the approval command. The
  record names the server and the tool, so a tool a server removed can be found.
- Rejected or not built: `not_approved` for every granted tool that is not served,
  which records a tool the server does not have as waiting for approval.

### 2026-12-04: two requests that miss the tool list cache at once both fetch

- Why: the second fetch costs one more list read on a server and nothing else, and
  the later list replaces the earlier.
- Rejected or not built: a lock per server and caller that makes the second request
  wait for the first fetch, which adds state to the cache for a rare case.

### 2026-12-04: one review may spend up to $2.50

- Why: the review tool's default of $2.00 stopped the review of a pull request of 18
  files before it completed, and that review gave no findings. The cap is set in
  `.ai-code-review.toml`.
- Rejected or not built: keeping the default of $2.00.

### 2026-12-04: each tool server carries its own time limit, and the handler applies it

- Why: `ToolServer` gives `timeout_seconds`, and the request handler holds each list
  read and each call to it. The limit then holds for any implementation of
  `ToolServer`, and `GatewayParts` keeps one mapping of servers by name.
- Rejected or not built: a second mapping in `GatewayParts` from a server's name to
  its time limit, which has to be kept in step with the first.

### 2026-12-04: a call and the list read of its approval check each get the full limit

- Why: a slow list read does not shorten the time the call has, and a call cut short
  may already have changed something on its server. The list is usually served from
  the cache, so most calls wait on the server once.
- Rejected or not built: one limit shared by both, under which a caller never waits
  longer than `timeout_seconds`. Now a call whose list is not kept can wait up to
  twice the limit.

### 2026-12-05: from build step 9, each build step is reviewed and merged on its own

- Why: one build step of stage 3 is as large as a whole earlier stage, and each
  review reads a small change. This replaces "each stage of the build is reviewed
  and merged on its own" of 2026-12-04 for the steps that are left.
- Rejected or not built: one pull request for steps 9 and 10 together.

### 2026-12-05: a server's JSON-RPC error on a call reaches the caller with status 400

- Why: the errors a server most often returns on a call, such as invalid params, are
  the caller's to correct, and the MCP specification gives them 400. The caller gets
  the server's code and the gateway's own message, and the request is recorded with
  the outcome `server_error`.
- Rejected or not built: 502, the status of a failed server, which a caller's code
  may send again.

### 2026-12-05: the gateway is started with Uvicorn, and the package has no command of its own

- Why: `uv run uvicorn --factory
  mcp_gateway.gateway_from_settings:create_app_from_environment` starts the gateway,
  and the host, the port and the number of workers are Uvicorn's own options, so the
  package repeats none of them.
- Rejected or not built: a `mcp-gateway` command that reads the host and the port and
  starts Uvicorn itself.

### 2026-12-05: the built recorder logs each record and never refuses a call

- Why: the built recorder writes one JSON line per record through Python's logger
  `mcp_gateway.call_records`. Python's logging does not raise when a handler fails,
  so a log that cannot be written loses the record and the call still goes through.
  A template that needs no store to run is worth that. A recorder that must not lose
  a record is swapped in, writes to its store and raises.
- Rejected or not built: a built recorder that writes to a file or a database and
  refuses the call when the write fails.

### 2026-12-05: the built recorder catches a log that cannot be opened or written

- Why: the entry "the built recorder logs each record and never refuses a call" of
  2026-12-05 says Python's logging does not raise when a handler fails. That holds
  for most handlers and not for all: a file handler that opens its file at the first
  line raises `OSError` when the file cannot be opened. The recorder catches
  `OSError`, says on standard error that a record was not logged, and the call goes
  through, as the earlier entry meant.
- Rejected or not built: catching every error a handler can raise. Any other error
  is a fault in the handler, and the call it stops gets 503.

### 2026-12-05: `gateway.example.toml` holds one server and one caller of the user's own

- Why: `examples/gateway.toml` already holds the settings of the two example servers.
  The file a user copies is for their own server, with a placeholder server, caller
  and grant. `.env.example` names the variables of both files, in two groups.
- Rejected or not built: a `gateway.example.toml` that repeats the example's two
  servers and three callers. It would work against the example servers at once, and
  the same settings would live in two files that can drift apart.

### 2026-12-05: the review runs by hand, not from a workflow on each pull request

- Why: a repo made from the template inherits the workflow, and without the two model
  keys in its Actions secrets the review fails on the first pull request. The review
  by hand in `docs/agents/REVIEW.md` is the one path. This replaces the entry of
  2026-12-04 on the workflow.
- Rejected or not built: keeping the workflow; a guard that skips the review when the
  keys are missing.

### 2026-12-06: Add the community files from agent-repo-template 2026-12-06.1

- Why: the repo is public, and GitHub's Community standards checklist looks for a code of
  conduct, a contributing guide, a security policy, issue templates and a pull request
  template. All five were added; security reports go through GitHub's private
  vulnerability reporting.
- Rejected or not built: an email or forwarding address for reports, since the maintainer
  is one person; the Contributor Covenant, whose promise to investigate every report one
  person cannot keep.

### 2026-12-17: the spec and the README say that the gateway controls access only when a server refuses direct calls

- Why: an agent that can reach a server directly, and is accepted there, passes no
  grant, no approval and no record. A team could pass every test of the gateway and
  not have the control it expects.
- Rejected or not built: leaving the condition unsaid.

### 2026-12-17: one test runs the official Python MCP SDK's client against the gateway

- Why: the gateway, its server client and both example servers are written in this
  repo from one reading of the revision, so they can agree with each other and still
  differ from another implementation. The SDK is a development dependency only, pinned
  to one version, and nothing in `mcp_gateway/` or in `examples/` imports it. The entry
  of 2026-12-04, "the protocol is written by hand, with no MCP SDK", stands.
- Rejected or not built: the SDK inside the gateway or the example servers; tests with
  more than one outside client.
