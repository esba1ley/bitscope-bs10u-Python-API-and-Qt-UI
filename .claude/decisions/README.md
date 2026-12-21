# Decisions

One file per crystallization checkpoint: the moment a concept hardens into a
commitment. Approving a plan is one. One file per entry means two people never
edit the same file, so parallel branches merge without conflict.

## Naming

`<UTC-timestamp>-<user>-<slug>.md`, e.g.
`20261021T171500Z-jdoe-cache-layer.md`.

- Timestamp: ISO 8601 basic format, UTC, no colons. First, so `ls` lists
  entries oldest first.
- User: the part of `git config user.email` before the `@`.
- Slug: short kebab-case summary.

Create with `claude-decision <slug>`. Refer to an entry by its filename
without `.md`.

## Rules

- Never edit an entry after it is merged, with one exception. A decision that
  replaces an earlier one, in whole or in part, lists it under `supersedes:`.
  In the same commit, the earlier entry gets the new one's name added to its
  `superseded_by:` list. That line is the only edit allowed; the earlier body
  stays as written. The newer entry says which part it replaces.
- Record the decision's real date in `date:`. It can differ from the filename
  timestamp when an entry is written after the fact.
- When a decision changes the architecture, update `ARCHITECTURE.md` too.
- A plan approval records what the plan commits to and the alternatives it
  beat. `PLAN.md` cites it on its first line.

## Entry template

```markdown
---
date: YYYY-MM-DD
author: <user>
supersedes: []
superseded_by: []
---

# <short decision title>

- **Concept:** <what was under discussion>
- **Decision:** <what was committed>
- **Reasoning:** <why it crystallized>
```
