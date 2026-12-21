---
date: 2026-12-20
author: esbailey
corrects: []
---

## 2026-12-20 — `capture()`'s dual-channel warm-up, fixed the mixed way

Carried forward from Phase 9's close. Measured first with
`spike/probe_dual_warm_up.py`: entry into two-channel analog mode from a
one-channel capture, 30 times per warm-up variant, in AnalogChop and
MacroChop. The generator was on CHA and the Uno's idle line on CHB.

**What the bench showed:**
- **AnalogChop never swapped**, even with no warm-up.
- **MacroChop swapped 16 of 30** with no warm-up.
- **The dump settles it, as in mixed mode.** A short capture alone left
  15 of 30 swapped; adding a 2-sample dump left none.
- **The short warm-up took 209 ms in MacroChop, longer than the old one.**
  Timing register variants found the cause: with `TraceIntro` 0 a
  MacroChop capture takes ~177 ms however short it is, and ~20 ms with 32
  pre-trigger samples. That also explains September's puzzle, "a minimal
  warm-up is *slower* than a full one (291 against 105 ms)", which had
  closed the question then. It was the zero intro, not minimality.

**The fix.** `capture()` and `capture_mixed()` now share one warm-up:
- a 32 + 32 sample, unprescaled, free-running capture in the planned mode;
- then a 2-sample dump.

Channel validation now runs before the warm-up, so bad arguments fail
before anything is sent. Test-first: the protocol tests were rewritten for
the new warm-up and failed first. A new bench test, a fresh dual capture
triggered on CHB catching the Uno's one burst, fails against the old driver
and passes against the new. Hardware tier: 107 passed, 2 skipped.

**Still open:** why the mixed warm-up with `TraceIntro` 0 measured fast
(~49 ms). The mode is different; both now use 32 + 32.

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit 5f77641b0c65). Body unchanged.*
