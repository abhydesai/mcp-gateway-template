# MCP gateway template

A small MCP gateway to start from: one MCP endpoint that a company's agents connect to
instead of connecting to each MCP server directly. MCP, the Model Context Protocol, is
how an agent lists and calls the tools a server offers.

The gateway exists to control access. It decides which caller may see and call which
tools, serves only tools whose definitions a person has approved, reaches each server
under a credential chosen for the caller, and records every call before it is made.

It is a template, not a finished product. It builds the least that makes a gateway work,
puts each part that differs between uses behind a swap point, and lists what it leaves
out and where each would attach.

## Status

The design is written and the build has started. The types, the errors, the loaders
of the settings file and the approved tools file, and the function that reads and checks
an MCP request are built. So is the request handler, which answers `server/discover`,
lists a caller's granted and approved tools, sends a granted and approved tool call to
its server within the server's time limit and writes the records. The rate limiter
is built too, and so are the HTTP app with `POST /mcp` and `GET /healthz`, the
client that reaches a server and the wiring that builds the app from a settings
file. The gateway starts under Uvicorn, and the approval command writes the
approved tools file. The two example servers and their settings are in `examples/`.
The files to copy and start from are not built yet.
`docs/SPEC.md` describes how the gateway will work, and
`docs/work/build-the-gateway.md` lists the build steps.

## How it works

![The path of one tool call through the gateway](docs/images/architecture.svg)

The diagram follows one tool call. A request to list tools takes the same first steps,
then reads the tool list of each server the caller has a grant on and returns the tools
that are both granted and approved. The steps are described in `docs/SPEC.md`.

## Files

| File | What it holds |
|---|---|
| `AGENTS.md` | How to work in this repo |
| `docs/SPEC.md` | How the gateway works, what is built and what is not |
| `docs/spec/gateway.md` | The request path in detail: types, swap points, settings, errors, rules |
| `docs/DECISIONS.md` | What was chosen and what was turned down |
| `docs/TECH_STACK.md` | The main technology choices |
| `docs/work/build-the-gateway.md` | The build steps |
| `CHANGELOG.md` | What changed in each version |
| `LICENSE` | The MIT license |
