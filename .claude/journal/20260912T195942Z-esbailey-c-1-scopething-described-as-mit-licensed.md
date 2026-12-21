---
date: 2026-09-12
author: esbailey
corrects: []
---

### C-1 · scopething described as MIT-licensed

**Wrong because** the licence was asserted from memory and never read. It is
BSD-2-Clause (Jonathan Hogg, 2016). `rveen/bitscope` was likewise called BSD; its
text is verbatim ISC, which GitHub cannot classify and reports as `NOASSERTION`.

**Surfaced by** checking before making a licensing-dependent decision — the error
was already committed in `.claude/CLAUDE.md` at that point.

**Lesson.** Never state a licence without reading the licence file. Both are
permissive and the practical conclusion did not change, but a decision record
resting on a misremembered licence is worthless. Fixed in `975fe81`.

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit 6fe2bbad0e03). Body unchanged.*
