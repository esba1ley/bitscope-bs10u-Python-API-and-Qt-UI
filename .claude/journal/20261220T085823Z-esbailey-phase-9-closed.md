---
date: 2026-12-20
author: esbailey
corrects: []
---

## 2026-12-20 — Phase 9 closed

All four exit criteria are met, and the bench owner agreed to close the phase
with mixed capture built and its limits recorded (D-0035). The final full
hardware tier, with every bench wired (loopback, logic, UART, mixed), passed
104 with 2 skipped. The sigrok-cli cross-check and the wiring check also
passed.

The phase's specs and plans in `.claude/specs/` were deleted on closing, as
that directory's rule asks. ARCHITECTURE, DECISIONS and this journal carry
what they held, and git history keeps the documents themselves.

**Carried forward:**
- ~~`capture()`'s dual-channel warm-up: C-47's flaw, and whether a dump alone
  settles the analog phase too.~~ Done the same day; it does (entry below).
- Untested warm-up skipping when switching between two-channel mixed modes.
- The deferred minors from the last two reviews.

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit 1b1df4b58e84). Body unchanged.*

*"entry below" refers to `20261220T180024Z-esbailey-capture-s-dual-channel-warm-up-fixed`.*
