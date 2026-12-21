---
date: 2026-12-20
author: esbailey
corrects: []
---

### C-47 · A warm-up capture that consumed the event it was warming up for

**What happened.** `capture_mixed` discards one capture on entering
two-channel mode, so the channels settle into their places (C-13's fix,
copied). It armed that warm-up with the caller's own trigger. With a one-shot
source, an Uno sending one burst, the warm-up triggered on the burst. The
capture that counted then waited for a second burst that never came, and
timed out with an idle line.

**How it surfaced.** Every two-channel hardware test triggered on L4 failed,
and every one-channel test passed. The difference was the warm-up. The
protocol tests could not see it: they script both exchanges, and a script has
no events to consume.

**The fix, in three attempts:**
1. **A warm-up that free-runs on a short timeout in the caller's timebase.**
   The final review then found it could not enter two-channel mode for any
   window past ~0.56 s: its timeout overflowed the counter.
2. **A short, unprescaled warm-up with no dump.** It left 20 of 20 entries
   swapped, because the dump, not the capture, settles the order.
3. **A short warm-up plus a 2-sample dump.** About 80 ms. The full dump had
   taken ~150 ms, which raced the Uno's burst.

The bench tests pass. Each step had a test that failed first.

**The reusable part.** A step added to fix device state was given the
caller's settings because they were to hand, not because it needed them.
Give such a step the least it needs. But find out what "the least" is by
measuring: "it is the capture that settles it" was inherited from C-13's
prose, and was wrong. `capture()`'s own warm-up arms with the caller's
trigger and dumps everything; it is open.

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit 853ed72d278f). Body unchanged.*
