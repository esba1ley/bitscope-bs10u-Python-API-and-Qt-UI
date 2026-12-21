---
date: 2026-09-13
author: esbailey
corrects: []
---

### C-13 · Dual-channel capture silently swaps its two channels

**Symptom.** With the generator jumpered to channel A, a dual-channel capture
returned the tone labelled `B` and a flat trace labelled `A` --- intermittently.
Single-channel captures of A and of B were both correct at the same moment, and
the whole 45-test hardware tier passed.

**How it surfaced.** By accident, and only because of a redundant check. After
the jumper was moved back to A, a dual-channel capture was used as a quick
"is the signal where I think it is" sanity readout. It said B. The hardware tier
had just passed on A, so one of the two had to be wrong. Had the sanity check
been single-channel --- the obvious way to write it --- the contradiction would
never have appeared.

**Diagnosis.** Measured, not reasoned:

1. Single-channel captures of A and B are always right; only dual is affected.
2. Repeating a dual capture swapped it 20-50 % of the time, varying between
   runs. A coin flip means a phase, not an index error.
3. Re-dumping the same trace at `SampleAddress + 1` recovered channel A's tone
   exactly --- 14912 counts peak-to-peak against 64 --- in 16 of 16 trials. The
   fault is precisely a one-sample interleave phase error in the dump start.
4. Nothing the driver reads predicts the phase. Raw trace-address parity gave
   3/21 against 5/19; `trace_intro` and the stop cause were constant. The
   existing `address -= address % 2` alignment at `capture.py:578` does hold ---
   the computed start was even in every single capture observed --- so it is
   not that the alignment fails, but that "channel 0 lives at even offsets" is
   not true of every trace.
5. A preceding **single-channel** capture is what provokes it. Thirty dual
   captures in a row, with no single-channel capture between them, came back
   correct every time.

**Fix.** Found by asking whether a reset between the two modes would make it
repeatable. It does not --- but the question led to measuring the transition
itself, which turned out to be the whole story:

| between the single- and dual-channel capture | swapped |
|---|---|
| nothing (control) | 9/30 |
| `!` reset | 11/30 |
| `K` cancel then `!` | 10/30 |
| `U` reconfigure | 8/30 |
| rewriting the dump registers | 8/30 |
| **one discarded dual-channel capture** | **0/30** |

No reset settles the phase; performing the capture does. Taking it further:
the 1st dual capture after a single-channel one was wrong 8/30, the 2nd 0/30,
the 3rd 0/30 --- and in none of the 8 runs whose first was wrong was the second
also wrong. So the phase does not latch to whatever the first capture drew; it
settles to the correct one. The reverse transition is unaffected (0/30 on each
channel).

`capture()` therefore discards one capture when entering dual-channel mode and
returns the next, tracking the previous channel count on the virtual machine.
The cost is one extra capture, about 105 ms, paid on the transition only --- not
on a run of dual captures. A minimal warm-up capture also works but is *slower*
(291 ms against 105 ms for a full one), so there is nothing to gain by shrinking
it.

**Confirmed on the other channel.** The jumper was moved to B and the whole
thing re-run, including an A/B control that bypasses the fix by calling
`_capture_once` directly: 7/30 swapped bypassed, 0/30 with the fix active,
against 8/30 and 0/30 measured on A. So the fault is channel-independent, and
moving the jumper did not coincidentally hide it --- the fix is what changed the
outcome. The full hardware tier passes on either channel
(`--loopback-channel=B`).

**Status.** Fixed. The hardware test that reproduced it now passes and stays in
the suite as a regression guard, still with the single-channel capture that
provokes the fault --- without it the test would pass even against the bug.

**Lessons.**

- *The user's question was better than my plan.* I had written this up as needing
  a bench session to find a phase register. "What if you force a reset first?"
  was answerable in one experiment, and although the answer was *no*, setting up
  to measure it is what exposed the transition as the variable that mattered.
- *Measure the intervention you doubt, alongside the ones you believe.* The
  discarded-capture case was included as a control, not as a candidate fix.

**Lessons.**

- *A passing hardware tier proved less than it appeared to.* Every loopback test
  captures one channel. Dual-channel capture had no coverage asserting **which**
  channel was which, so a complete swap was invisible to the suite.
- *Two ways of measuring the same physical fact are worth the redundancy.* The
  contradiction between them is the whole signal; neither alone was suspicious.
- *"Intermittent" is a measurement, not a verdict.* Counting the rate
  (20-50 %) is what ruled out an index error and pointed at phase, and the
  `+1` re-dump turned a hypothesis into a number.

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit 7055247dfec1). Body unchanged.*
