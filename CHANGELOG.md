# Changelog

What changed in each version of the template, for someone who started from an earlier
one. Add an entry when a change is one a user of the template would notice.

A version is named by its date and is a git tag of the same name. A second version on
the same day adds a number, as in `2026-12-04.1`.

## Unreleased

- An "At scale" section in `docs/SPEC.md`, with a short one in the README: what
  breaks first as the gateway grows, the sign of it, and where each fix attaches.
- A code of conduct, a contributing guide, a security policy, issue forms and a pull
  request template, from agent-repo-template 2026-12-06.1.
- `docs/SPEC.md` and the README say that the gateway controls access only when each
  server refuses calls that do not come through it.
- A test in which the client of the official Python MCP SDK lists the tools and calls
  one through the gateway, `tests/test_outside_mcp_client.py`. The SDK, `mcp` 2.3.0, is
  a new development dependency; the gateway's own dependencies are unchanged.

## 2026-12-05.1

- The review workflow, `.github/workflows/review-pull-requests.yaml`, is removed. A
  pull request is reviewed by hand before the merge, as `docs/agents/REVIEW.md`
  describes.

## 2026-12-05

The first version. It holds everything `docs/SPEC.md` describes:

- `POST /mcp` in revision 2026-07-28 of MCP over Streamable HTTP, for
  `server/discover`, `tools/list` and `tools/call`, answered as one JSON object, and
  `GET /healthz`.
- A gateway key per caller, read from `Authorization: Bearer <key>`. A caller is an
  agent and, optionally, the person it acts for.
- Servers, callers and grants in `gateway.toml`. A grant gives a caller a whole server
  or named tools, and names the credential the gateway sends that server for that
  caller. Nothing is granted by default.
- One merged tool list of the caller's granted and approved tools, each name prefixed
  with its server's name.
- An approved tools file, and the command that writes it: `uv run python -m
  mcp_gateway.approve_tools`. A tool that is new or changed on its server is withheld
  until a person approves it.
- A record that a call was allowed, written before the call is sent, and a record for
  every request with a known key, each as one JSON log line.
- A rate limit per caller and a copy of each server's tool list, both in memory, and
  a time limit per server.
- One error shape, with a server's failures mapped to fixed statuses.
- Eight swap points, each with one built implementation, named in one wiring function.
- Two example MCP servers in `examples/`, with the settings that put both behind the
  gateway for three callers.
- `gateway.example.toml` and `.env.example` to copy, and `docs/agents/START.md` with
  the steps an agent follows to turn the template into someone's own gateway.
- `ai-code-review` runs on each pull request into `main` from a branch of the repo,
  from `.github/workflows/review-pull-requests.yaml`. It needs `OPENROUTER_API_KEY`
  and `ANTHROPIC_API_KEY` in the repo's Actions secrets.
