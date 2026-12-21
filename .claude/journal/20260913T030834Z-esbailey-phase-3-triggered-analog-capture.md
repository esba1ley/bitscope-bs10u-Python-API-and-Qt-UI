---
date: 2026-09-12
author: esbailey
corrects: []
---

## 2026-09-12 — Phase 3: triggered analog capture

First samples off the instrument. `bitscope/capture.py` plans a capture — mode,
timebase, trigger windows — as a pure function before touching the device, so the
arithmetic is testable without hardware; `bitscope/generator.py` drives the AWG,
the first time this driver makes the device drive a pin.

The loopback works: 1000 samples in order, triggered at the requested position,
0.46 % residual against an ideal sine.

**The interesting work was in not stopping there.** A 0.46 % residual could have
been written off as noise. Two cheap experiments said otherwise: capturing the
same signal repeatedly gave residuals correlating at r = +0.87, and the residual
spectrum peaks at exactly 2x the fundamental. So it is second-harmonic
distortion in the analog chain, with only ~25 counts RMS of genuine noise
underneath. The obvious suspect — 8-bit wavetable quantisation — is ruled out by
arithmetic: it would contribute ~17 counts RMS spread broadband, not 69
concentrated at one harmonic. What cannot be settled without external gear is
*where* the distortion arises: generator output stage, channel A input, or
loading between them.

**A plan error surfaced.** Phase 3's second exit criterion said the sample rate
could be verified against the internal generator, "which needs no external
gear". That is wrong in principle, not merely optimistic: the generator's
frequency derives from the same primary clock as the sampler, so measuring one
against the other is self-referential. The observed samples-per-cycle equals the
programmed ratio however wrong the absolute clock is, and the 0.001 % agreement
obtained proves only internal consistency. The criterion is recorded as unmet.
Writing an exit criterion before understanding the measurement is the same class
of mistake as Phase 1's, where a criterion assumed evidence that did not exist.

**A real bug, found by the hardware refusing to run.** The auto-trigger timeout
was computed from the requested wait alone, omitting the time needed to fill the
post-trigger buffer, so it would have expired mid-capture. The device surfaced
it immediately as an out-of-range counter value.

**Three test failures, none of them the code's fault.** A trigger-window sum that
forgot the pre-trigger edge filter; a generator frequency beyond what the minimum
clock divider allows at 50 samples per cycle (a real constraint, ~24 kHz, now
documented in its own test); and a square wave sampled across only half a cycle,
so it never showed its low level. Worth noting because the reflex on a red test
is to suspect the code.

**C-6 for the third time.** Twice more I wrote a multi-step patch script that
asserted late and persisted only at the end, so a failed anchor silently
discarded every earlier edit. The habit that works — write after each step, print
what was done — is already in this log, and I still reached for the other one.

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit fd23067a16ff). Body unchanged.*
