---
date: 2026-09-21
author: esbailey
corrects: []
---

### C-28 · The calibration spike measured in the worst place available

`measure_dc` captured without passing `volts=`, which selects the **widest**
window --- whose bottom sits at `converter_lo_min`, inside the knee where the
converter saturates and the model is a straight line drawn through a curve. The
spike existed to establish the voltage scale, and it was taking its reference
reading in the one region the model is known to fit worst.

Caught by a disagreement that should not have existed: a careful by-hand
measurement of the same 3.3 V rail read 3.2930 V, the spike read 3.1347 V. Same
instrument, same input, same minute --- 4.8 % apart. Converted volts are meant
to be window-independent, so one of the two had to be wrong about something.

Sweeping the window settled it, and the answer was reassuring rather than
alarming: every window clear of the knee agrees within 0.3 %, and only the two
nearest the clamp fall away, the widest by 0.16 V. Not a new defect --- the
documented knee, behaving as documented, being sampled at exactly the wrong
point by a default nobody had thought about.

Two things worth keeping. **A default that is convenient is not a default that
is correct**: `volts=` unset means "widest", which reads as "most general" and
is in fact "least accurate". And *the discrepancy was only visible because the
same quantity was measured two ways.* Had the spike been the only measurement it
would have returned k = 1.05272 with no sign of trouble, and a 5 % modelling
error would have been folded permanently into the constant it was establishing.
The by-hand cross-check was not diligence, it was the whole safeguard.

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit 376da615b572). Body unchanged.*
