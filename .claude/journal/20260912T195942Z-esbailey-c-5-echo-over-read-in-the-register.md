---
date: 2026-09-12
author: esbailey
corrects: []
---

### C-5 · Echo over-read in the register probe

**Symptom.** Every register read returned empty, from commands that were visibly
correct on the wire.

**Cause.** The echo was consumed with a "read at least `len(cmd)` bytes" loop. The
reply follows the echo with no gap, so a chunked read returned echo-tail and reply
together — the reply was swallowed into the echo buffer and discarded. The fix is
an exact-length read.

**Surfaced by** dumping the raw transcript instead of theorising. The bytes showed
`--> b'21@p'` / `<-- b'2'` / `<-- b'1@p\r00\r'` and the cause was immediate.

**Lesson.** The symptom pointed nowhere near the cause — it looked like a device
or addressing problem and was neither. On a protocol bug, read the bytes first.
This is now a first-class warning in `.claude/CLAUDE.md` because it will recur for
anyone writing a transport against this device.

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit 6fe2bbad0e03). Body unchanged.*
