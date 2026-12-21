---
date: 2026-09-12
author: esbailey
corrects: []
---

### C-9 · Transactions concatenated commands instead of merging them

**Symptom.** A batched write emitted `20@01s21@0es` where `20@01z0es` was
expected.

**Cause.** `transaction()` accumulated already-encoded *commands* and joined the
byte strings, which is valid but defeats the entire purpose: each fragment
re-seeds the address pointer, so batching saved nothing. The fix stages *values*
and compiles them once on exit.

**Lesson.** The failing test was right and the implementation was wrong -- which
is the useful direction for a test to fail in. Writing the expectation from the
stated purpose ("batch into one command") rather than from the implementation is
what caught it.

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit 71a096e2583c). Body unchanged.*
