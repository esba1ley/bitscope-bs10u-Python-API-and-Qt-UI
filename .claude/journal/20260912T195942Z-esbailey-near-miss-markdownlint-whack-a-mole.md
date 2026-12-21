---
date: 2026-09-12
author: esbailey
corrects: []
---

### Near miss · markdownlint whack-a-mole

Converting bold pseudo-headings to real headings to satisfy MD036 immediately
tripped MD001 (heading increment) and MD024 (duplicate headings), because every
phase has an "Exit criteria" section. Resolved with a `.markdownlint.json`
(`MD024: siblings_only`) rather than by contorting the document to suit default
lint rules. Configure the linter; do not let it edit your prose.

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit 6fe2bbad0e03). Body unchanged.*
