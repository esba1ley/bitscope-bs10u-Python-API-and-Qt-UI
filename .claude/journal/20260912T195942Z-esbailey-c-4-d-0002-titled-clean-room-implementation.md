---
date: 2026-09-12
author: esbailey
corrects: []
---

### C-4 · D-0002 titled "clean-room implementation"

**Wrong because** clean-room means no exposure to the reference implementation,
and `scopething`'s `vm.py` had already been read when the entry was written. The
accurate description is permissive derivation with attribution.

**Surfaced by** the licensing decision forcing precision on a term used loosely.

**Lesson.** Terms of art in a decision record are load-bearing; someone will later
rely on "clean-room" meaning what it means. Amended in place rather than rewritten,
so the record shows the correction. `THIRD_PARTY_NOTICES.md` now carries the
upstream notices.

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit 6fe2bbad0e03). Body unchanged.*
