---
date: 2026-09-12
author: esbailey
corrects: []
---

### C-6 · Doc patches silently skipped, commit proceeded anyway

**Symptom.** A commit landed with two of four intended file edits missing.

**Cause.** Two compounding mistakes. The patch script anchored on text that an
earlier markdownlint fix had already reformatted, so its assertion failed and it
exited before writing. And the shell block ran `git add`/`git commit` on
subsequent *lines* rather than chained with `&&`, so the commit proceeded despite
the failure.

**Surfaced by** reading `git show --stat` rather than assuming the commit matched
the intent.

**Lesson.** Chain dependent shell steps with `&&`. Verify what a commit actually
contains, not what it was meant to contain. Fixed in `3b2de2d`.

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit 6fe2bbad0e03). Body unchanged.*
