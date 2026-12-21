# Journal

Work log. One file per work session: what was done, which files changed, how it
was verified, and what was left open. Sessions that settle nothing still get an
entry. One file per entry means two people never edit the same file, so
parallel branches merge without conflict.

## Naming

`<UTC-timestamp>-<user>-<slug>.md`, e.g.
`20261021T171500Z-jdoe-cache-benchmarks.md`.

- Timestamp: ISO 8601 basic format, UTC, no colons. First, so `ls` lists
  entries oldest first.
- User: the part of `git config user.email` before the `@`.
- Slug: short kebab-case summary of the session.

Create with `claude-journal <slug>`. Refer to an entry by its filename without
`.md`.

## Rules

- Write the entry before the session ends, not after the fact. Record what
  actually happened: failed verification, skipped steps, surprises.
- Never edit an entry after it is merged. An entry that corrects an earlier one
  lists it under `corrects:` and says what was wrong; the earlier file stays as
  written, so the log shows what was believed at the time.
- Don't restate decision reasoning — cite the decision entry instead.
- After writing the entry, rewrite `STATUS.md` with its **Last session**
  bullet naming it.

## Entry template

```markdown
---
date: YYYY-MM-DD
author: <user>
corrects: []
---

# <session summary>

<what was done this session>

Changed:
- <file> — <what changed>

Verified: <how — including verification that failed or was skipped>

Still open: <what was left unresolved>
```
