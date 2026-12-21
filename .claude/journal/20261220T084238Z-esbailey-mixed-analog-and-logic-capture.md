---
date: 2026-12-20
author: esbailey
corrects: []
---

## 2026-12-20 — Mixed analog-and-logic capture

The last of Phase 9's work. The bench owner asked for both analog channels
and all eight logic inputs together, triggered on either. The bench owner
ruled up front: if L6 and L7 cannot trigger in mixed mode, refuse them; if
the bench blocks something, ship what works and record the limit.

**Measured first** (`spike/probe_mixed.py`, `spike/mixed_checks/`), on a
bench that is the loopback, logic and UART benches plus the Uno's TX on CHB:
- the 6144-sample rings, and the logic byte on `DumpChan` ≥ 128;
- every mode's rates;
- the analog record's constant 3-logic-sample lag, timed on the Uno's fast
  edges because the generator's are too slow to tell a delay from an
  offset;
- the C-13-style swap on entry.

**Three things went differently than designed:**
- **Edge placement follows the mode, not the trigger kind.** The design had
  it the other way. Both kinds land at `TraceIntro − trigger_outro`, so the
  planner needed no trigger-kind field at all.
- **The logic trigger needs SpockOption's comparator trigger type.** With
  "sampled analog" (what pure logic mode uses) a pattern never fires.
  Level triggers (`TriggerIntro` 0) never fire at all. Found by mapping each
  bit as an edge trigger.
- **The end address's parity looked like it predicted the swap.** It did in
  one run, then reversed in the next. What held across both was "first
  capture after another mode", so the fix is C-13's warm-up.

**Two findings came from the bench tests and the figure, not the probe:**
- A warm-up armed with the caller's trigger consumed the Uno's one burst
  (C-47).
- With an analog trigger, logic bits 6 and 7 carry the comparators, not
  L6/L7. The mixed figure showed "L6", which is tied high, toggling with
  the UART line. Shipped as a limit: those pins are marked unavailable and
  refused by name.

Hardware tier: 102 passed, 2 skipped with every bench wired.

**Open:**
- Whether `capture()`'s own dual-channel warm-up has C-47's flaw. It arms
  with the caller's trigger too [Likely]. Not changed here: it is outside
  this work, and the change wants its own bench check.
- Whether end-address parity has anything to do with C-13. Probably not,
  given the reversal; untested for pure analog chop.
- Whether a dump alone also settles C-13's analog phase. The mixed finding
  says the dump, not the capture, does it. If the same holds for analog,
  `capture()`'s warm-up could shrink to one short capture and a 2-sample
  dump.

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit 853ed72d278f). Body unchanged.*
