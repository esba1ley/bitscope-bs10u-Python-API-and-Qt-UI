---
date: 2026-12-20
author: esbailey
corrects: []
---

## 2026-12-20 — The warm-up's record, corrected after a fresh review

A fresh reviewer read the warm-up change (`5f77641`). It found no code bug,
but the written record was wrong. The swap counts and the "50–80 ms" in the
docs came from the first probe's hand-built warm-up with `TraceIntro` 0, not
the 32 + 32 warm-up that shipped. One user page, `docs/capture.rst`, was never
updated. See C-48.

**Fixed:**
- The probe now runs the driver's own warm-up. The shipped warm-up: 0 of
  410 entries swapped across all seven two-channel modes, 52 ms each.
- **Measuring it found that a no-warm-up baseline depends on history.**
  Mixed entry swapped 0 of 20 after a logic capture ending on a 0.02 s
  timeout, and 20 of 20 after one ending on 0.05 s. The mixed bench test
  had been entering from the non-swapping history, so it would have passed
  without the fix. Both entry tests now use the 0.05 s history, and each
  fails with the warm-up disabled.
- **Code, test-first:**
  - `capture()` clears its dual state before its first write, as
    `capture_mixed()` does, so an interrupted capture can't skip the next
    warm-up;
  - the warm-up no longer copies a long idle filter, which could stretch it
    to ~130 ms;
  - a timeout the real capture would refuse is now refused before the
    warm-up sends anything.

ARCHITECTURE's "Dual-channel capture" is now the one home for the numbers,
each with its variant and history. The mixed section, the docstring, both
user pages and CLAUDE.md state conclusions and cite it.

Deferred: `_dual_warm_up` repeats `_capture_once`'s planning call, and
nothing pins that the two agree. The cause of the phase is still unknown.

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit 760d79c0d04f). Body unchanged.*
