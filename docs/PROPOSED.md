# Proposed

A dated list of what has been proposed for this repo and not yet agreed: a feature, a
fix or a change that someone raised and that may or may not be done.

## Keeping this list

- Add an entry when something is proposed and put off, so that it is not forgotten.
- Add new entries at the end.
- When the user agrees to a proposal, create its file in `docs/work/` and delete the
  entry here.
- When the user turns a proposal down, add an entry to `docs/DECISIONS.md` and delete
  the entry here.
- Before proposing something, search this file for an earlier entry on it.

## Entry format

```markdown
### YYYY-MM-DD: what is proposed, in one sentence

- Why: the reason, in a sentence or two.
```

## List

### 2026-12-17: one test in which a client or a server from outside the project speaks to the gateway

- Why: the gateway, its server client and both example servers are written in this repo
  from one reading of the MCP revision, and the example servers read a request with the
  gateway's own function. They can agree with each other and still differ from another
  implementation.

### 2026-12-17: the spec and the README say that the gateway controls access only when a server refuses calls that do not come through it

- Why: an agent that can reach a server directly, and is accepted there, passes no
  grant, no approval and no record. A team could pass every test of the gateway and not
  have the control it expects.
