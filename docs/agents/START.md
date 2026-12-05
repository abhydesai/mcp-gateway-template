# Starting your own gateway from this template

Follow these steps once, in order, in a repo that was started from
`mcp-gateway-template`. The last step deletes this file. In the template's own repo,
skip this file.

Change no code until step 3 is agreed. Ask the questions a few at a time and wait for
the answers.

## 1. Ask about the use

- What the gateway is for and who runs it.
- Its name, as it is written in a title, and whether the repo is public or private.
- Which MCP servers go behind it, and for each: whether it speaks revision 2026-07-28
  of MCP over Streamable HTTP, an older revision, or runs as a local process.
- Which agents will call it, whether each acts for a person, and whether each speaks
  revision 2026-07-28.
- What the agents use: tools only, or also resources, prompts or notices from a
  server.
- How a caller proves who it is: a fixed gateway key, or a sign-in through the
  company's identity provider.
- How each server knows whose data to return: a credential stored for each caller, or
  one each person obtains by signing in to the service.
- How tools are granted: to each caller by name, or by role or group.
- Who approves a tool's definition, and who reviews a change to the approved tools
  file.
- How many copies of the gateway will run at once, and where.
- What must be known about calls afterwards: a log to read, records to query, or
  records that hold arguments and results.
- How a change reaches `main` and whether `ai-code-review` reviews each change, as
  `docs/agents/REVIEW.md` describes.

## 2. Run the gateway as it is

Follow "Try the example" and "Send a request" in `README.md`. Ask the person to fill
in `.env`, here and wherever a later step needs a value in it. Do not ask for a key or
a credential in the conversation. Do not go on until a list and a call are answered
for each of the three callers and the record lines are printed. This shows the person
what they start from: two people who get their own notes from the same tool, and a
caller that is refused a tool it has no grant on.

If one of the person's servers speaks revision 2026-07-28, stop the example's gateway
and follow "Put your own server behind the gateway" with it. This shows that the
server's URL and credential work, and what its approved tools file looks like.

## 3. Agree what changes

Compare the answers with what is built. `docs/SPEC.md` lists what is built and, under
"Not built, and where each attaches", what is left out. The table below covers the
common cases.

| The answer | What it needs |
|---|---|
| Every server and agent speaks revision 2026-07-28, the agents use tools only, each caller has a fixed key and a stored credential, and one copy runs | Nothing new. Only `gateway.toml`, the approved tools file and `.env` change |
| A server that runs as a local process, or speaks an older revision | A new implementation of `ToolServer` |
| Agents on an older revision of MCP | The endpoint, as the "Not built" table says |
| Resources, prompts or notices | The matching rows of the "Not built" table |
| Sign-in through an identity provider | A new implementation of `CallerDirectory` |
| A credential each person obtains by signing in to the service | A new implementation of `ServerCredentials` over a token store |
| Grants by role or group | A new implementation of `AccessPolicy` |
| Approvals kept somewhere other than a reviewed file | A new implementation of `ApprovedTools` |
| More than one copy of the gateway | A new implementation of `RateLimiter` over a shared store. The tool list cache can stay one per copy |
| Records that can be queried, that hold arguments or results, or that must not be lost | A new implementation of `CallRecorder` |
| Deployment | A container and TLS around the start command. The template builds neither |

Show the person the list of what their answers need, in the order you would build it,
and say what stays as it is. Wait for the person to agree to the list. A swap point is
replaced in `build_gateway_parts` in `mcp_gateway/gateway_from_settings.py`.

## 4. Make the repo the person's own

- `README.md`: replace the title and the opening with the gateway's own name and use.
  Remove "Make it your own". Keep the sections on the example, on sending a request
  and on putting a server behind the gateway.
- `AGENTS.md`: under the first line, add the line "Started from
  [mcp-gateway-template](https://github.com/abhydesai/mcp-gateway-template), version"
  followed by the version in the template's `CHANGELOG.md`. Write the answers on the
  way of working under "Before the merge" and "Commits and pushes".
- `.github/workflows/review-pull-requests.yaml`: if `ai-code-review` reviews each
  change, ask the person to add the two secrets `docs/agents/REVIEW.md` names to the
  repo. If it does not, delete the file.
- `docs/SPEC.md`: rewrite "What the app does" for this gateway. Keep the rest, and
  update it in each change that alters how the gateway works.
- `docs/DECISIONS.md`: keep it. Its entries say why the gateway works as it does. Add
  an entry for each choice made in step 3, with what was turned down.
- `CHANGELOG.md`: replace its entries with one line that names the template version the
  project started from.
- `pyproject.toml`: set `name`, `description` and `version`.
- `gateway.toml`: write it for the person's servers, callers and grants, and commit
  it. It holds no keys and no credentials. Add the name of each new variable to
  `.env.example`.
- `approved_tools.json`: start it as `{}`, run the approval command for each server
  the gateway can already reach, as the README describes, and commit it. The person
  reads the definitions before the commit, because the gateway serves what the file
  holds.
- `examples/`: keep it. The tests of rule 28 in `docs/spec/gateway.md` run on it.
- `LICENSE`: keep the template's MIT text, which asks to stay with a copy of the
  template. If the person names a license for their own work, add it beside it.

## 5. Plan the first change and delete this file

If step 3 named anything to build, create the file for the first piece of work in
`docs/work/`, as `docs/work/README.md` describes. Then delete this file, its row in the
files table of `README.md` and the "Starting your own gateway" section of `AGENTS.md`.

Run `npm run check`, then ask the person to commit and push. Wait until the `check` job
has passed on GitHub.
