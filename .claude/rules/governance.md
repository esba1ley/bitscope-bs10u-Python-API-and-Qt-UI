# Project Governance

This project keeps its design record in `.claude/`. The rules below hold
whether or not the `governance` plugin is installed; the plugin only supplies
templates, helper scripts and shortcuts.

## What each file owns

Each fact has one owner. Where the same fact appears in two files, the owner
is right and the other copy is the one to fix or delete.

| File | Owns | Changes |
|---|---|---|
| `CLAUDE.md` | build and test commands, conventions, entry points | rarely |
| `ARCHITECTURE.md` | what the design is and why; each element marked **fixed** or **open** | when a decision changes the design |
| `decisions/` | what was committed to, and why | one new file per decision |
| `journal/` | what happened, session by session | one new file per session |
| `PLAN.md` | the approved plan now being carried out: scope, sequence, step states | as the work teaches; deleted when done |
| `STATUS.md` | nothing; it summarizes the others for a cold start | rewritten every session |

## Entries

- `decisions/` and `journal/` hold one file per entry, named
  `<UTC-timestamp>-<user>-<slug>.md`, e.g.
  `20261021T171500Z-jdoe-cache-layer.md`. The timestamp is ISO 8601 basic
  format in UTC. The user is the part of `git config user.email` before the
  `@`. The slug is short kebab-case.
- Create entries with `claude-decision <slug>` and `claude-journal <slug>`.
  Without the plugin, take the timestamp from `date -u +%Y%m%dT%H%M%SZ`;
  never type one by hand.
- Refer to an entry by its filename without `.md`. Each directory's
  `README.md` holds the entry template.
- Never edit an entry after it is merged, with one exception. A decision that
  replaces an earlier one, in whole or in part, lists it under `supersedes:`,
  and in the same commit the earlier entry gets the new one's name added to
  its `superseded_by:` list. A journal entry that corrects an earlier one
  lists it under `corrects:`; the earlier entry is not edited.
- When a decision changes the design, update `ARCHITECTURE.md` in the same
  commit.

## Plans

Plan mode writes its plan outside the repository. When the user approves a
plan, do this before implementing anything:

1. Write a decision entry recording the approval: what the plan commits to,
   and why this approach beat the alternatives.
2. Copy the approved plan to `.claude/PLAN.md`, with a first line citing that
   decision entry.

While the plan runs:

- Keep `PLAN.md` true. When the work shows that a step was wrong, missing or
  out of order, edit `PLAN.md` in that session and say why in the journal.
  A change to what the plan commits to is a new decision that supersedes the
  approval.
- Mark each step's state in `PLAN.md` when it changes. `PLAN.md`, not
  `STATUS.md`, is the record of which steps are done.
- There is one `PLAN.md` at a time. A new plan replaces the current one only
  through a decision that supersedes the current approval.

When the plan is finished, delete `PLAN.md` and record the finish in the
journal. A plan abandoned before it finishes also gets a decision entry that
supersedes its approval. Git keeps the history: `git log -- .claude/PLAN.md`.

## Status

- `STATUS.md` is short: plan position, last session, next step, blockers.
  Facts that have an owner are cited, not restated.
- Its **Last session** bullet names, in backticks, the journal entry it was
  written against, or says `none`. If a newer journal entry exists,
  `STATUS.md` is stale. Say so, and trust the owners.
- It has no frontmatter. The import drops frontmatter, so anything kept
  there never reaches Claude.
- It holds nothing that a git operation other than committing it can
  change: no current branch, no ahead or behind counts, no "not pushed".
  The file travels with every merge, checkout and push, and each of those
  would make such a fact false without touching it. Git reports these
  facts itself.
- `CLAUDE.md` imports it, so it is in context at session start.
- On a merge conflict, rewrite `STATUS.md` from the owners instead of merging
  it.

## Ending a session

Before the last turn of every session, including sessions that settle
nothing:

1. Write the journal entry: what was done, which files changed, how it was
   verified (including verification that failed or was skipped), and what is
   still open. Cite decision entries; do not restate their reasoning.
2. Update step states in `PLAN.md`, if a plan is running.
3. Rewrite `STATUS.md`, with its **Last session** bullet naming the new
   journal entry.

`/governance:wrap` does all three.

## Legacy single-file logs

If `.claude/DECISIONS.md` or `.claude/JOURNAL.md` exists, ask the user once per
session whether to split it into per-entry files (`/governance:split-legacy`).
If they decline, keep using the legacy file for the session; do not mix
formats.

## Reading without filling the context window

`ARCHITECTURE.md` and `PLAN.md` grow too large to read whole. Index, then
slice:

```bash
grep -nE '^#{2,3} ' .claude/ARCHITECTURE.md   # section map with line numbers
ls .claude/journal/2*.md | tail -1            # newest journal entry
grep -rl '<term>' .claude/decisions           # decisions that mention a term
```

Then read with an offset and limit bounded by the next heading. The newest
journal entry is usually the only one a session needs.
