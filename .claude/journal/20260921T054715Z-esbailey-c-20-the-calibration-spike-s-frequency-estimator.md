---
date: 2026-09-21
author: esbailey
corrects: []
---

### C-20 · The calibration spike's frequency estimator was biased, not noisy

`spike/calibrate_absolute.py` estimated frequency by interpolating a parabola
through an FFT peak. Swept against synthetic signals of known frequency across a
full bin, that estimator is wrong by up to **264 ppm**, depending on where the
tone lands within a bin. On the bench it disagreed with a crossing-based
estimate by 141 ppm on identical records.

The trap is that it is a **bias, not scatter**. Repeating the capture tightens
the standard error and leaves the error untouched, so the usual instinct —
average more — makes the number look better and no more correct. The script
existed specifically to produce a constant good to tens of ppm; the estimator
alone would have dominated that budget, invisibly.

Fixed by `estimate_frequency_crossings` in `bitscope/analysis.py` (D-0019),
which is flat to ≤ 15 ppm. `estimate_frequency` is deliberately unchanged: for
the GUI's live readout on a noisy record a spectral peak is the better idea, and
the bias is irrelevant to a display reading a few significant figures.

A second lesson sits inside the fix. The first replacement differenced the first
and last crossing, which is the obvious implementation; fitting *every* crossing
instead cut per-capture scatter threefold, because an ideal square edge carries
no slope to interpolate and one crossing is only ever known to within a sample.

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit a305a2036539). Body unchanged.*
