# Improve

Run this after the review fixes and before the merge.

1. Look at what went wrong on this change: the review's findings, what the person
   corrected and what the checks caught.
2. Compare each mistake with the log at the end of this file.
   - If it is not in the log, add it as one line.
   - If it is in the log, it has happened twice. Add the correction to `AGENTS.md`, or
     suggest a change to `docs/agents/STANDARDS.md` for the person to make. The review
     reads `STANDARDS.md` and does not read `AGENTS.md`. If a tool can catch it, add it to
     the checks instead. Then remove its line from the log.
3. Remove any instruction that is out of date. Don't remove or weaken a check; ask first,
   as `docs/agents/CHECKS.md` says.
4. Improve this file, so that the next round makes a better change. Keep this as the last
   step.

## Mistakes seen once

Add one line per mistake at the end: the date and what went wrong.

- 2026-12-04: a check added to one reader of a file (refusing `NaN` in the request body)
  was not added to the other reader of the same kind of file.
- 2026-12-04: a change added a new path through existing code (`tools/call` in the
  request handler), and its tests left out rules the existing paths already held (the
  last record that cannot be written, the rate limit).
- 2026-12-04: a value one request needs in two steps (the caller's credential, for the
  list read of the approval check and for the call) was looked up in each step, so the
  two steps could get different values.
- 2026-12-05: a comment, the spec and a decision said what a library does (Python's
  logging does not raise when a handler fails) and nobody had checked it against the
  library.
- 2026-12-05: the made-up data of a test lacked a field the code reads first (`ttlMs`
  on a page of a tool list), so the test passed before it reached the check it names.
