---
date: 2026-09-12
author: esbailey
corrects: []
---

### C-10 · The test suite hung for two minutes

**Symptom.** `pytest` never returned and was killed at the 120 s timeout.

**Cause.** Production code paces its deadline loops on the assumption that
`Link.read` *blocks* up to its own timeout -- true of pyserial, false of
`FakeLink`, which returns instantly. Combined with a `FrozenClock` that never
advanced, three tests span forever: the deadline could not arrive and the link
never yielded data.

**Lesson.** A test double has a timing contract as much as a data contract. The
clock now advances on every reading, and the blocking expectation is written
into the `Link` protocol docstring where an implementer will see it.

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit 71a096e2583c). Body unchanged.*
