---
date: 2026-09-21
author: esbailey
corrects: []
---

### C-25 · A test for timing that actually measured voltage

The hardware test written to catch C-24 used the generator's **sine**, and
failed at +18.7 samples with the fix demonstrably in place.

A slow sine crosses the trigger level at about 0.02 V per sample, so any
disagreement between the comparator threshold and the ADC's idea of the same
voltage becomes tens of samples of apparent *timing* error. The test could not
distinguish "the trigger index is wrong" from "the trigger level is wrong". A
square edge is vertical and immune: switching waveform dropped the measurement
from +17.5 to +0.44 samples with no code change at all.

The lesson is about sensitivity, not about sine waves. *A test is only a test of
the quantity it is most sensitive to.* Choose the stimulus that makes the
quantity you care about dominate — here a vertical edge for timing — and be
suspicious when a test's result depends strongly on something it is not about.

The sine was not useless, though: its sensitivity to level is exactly what made
it a good probe once pointed at the right question, and it is what exposed C-26.
The wrong tool for the measurement was the right tool for the next one.

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit a305a2036539). Body unchanged.*
