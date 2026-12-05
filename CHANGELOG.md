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
- `ai-code-review` runs on each pull request into `main` from a branch of the repo, from
  `.github/workflows/review-pull-requests.yaml`. It needs `OPENROUTER_API_KEY` and
  `ANTHROPIC_API_KEY` in the repo's Actions secrets.
