---
date: 2026-09-20
author: esbailey
supersedes: []
superseded_by: []
---

## D-0019 — Estimate calibration frequencies from crossings, not an FFT peak
**Status:** accepted · 2026-09-20

**Context.** `spike/calibrate_absolute.py` estimated frequency by interpolating
a parabola through an FFT peak. Swept across a full bin against synthetic
signals of known frequency, that estimator is wrong by up to **264 ppm**
depending on where the tone happens to fall within a bin. It is a *bias*, not
scatter, so repeating the capture cannot average it away. The constant being
derived from it is good to about 25 ppm, so the estimator would have dominated
the error --- and done so invisibly, since nothing in the output looks wrong.
On the bench the two estimators disagreed by 141 ppm on identical records.

**Decision.** Add `estimate_frequency_crossings` to `bitscope/analysis.py` and
use it for calibration. Leave `estimate_frequency` untouched for the GUI
readout and the spectrum view.

Fit *all* rising crossings rather than differencing the first and last: an
ideal square edge carries no slope to interpolate, so any single crossing is
known only to within a sample, and only averaging recovers the accuracy. That
choice alone cut per-capture scatter threefold on the bench.

**Alternatives rejected.**

- *Fix the FFT interpolator instead.* The exact three-point Hann formula was
  tried and measured **worse** (500 ppm worst case) as implemented here. A
  correct one exists, but it would still be bin-dependent and would need its own
  validation against known signals --- which is the work anyway.
- *Replace `estimate_frequency` outright.* Crossings are the worse estimator on
  a noisy or multi-tone record, which is precisely the live-display case. Two
  estimators with docstrings saying which is for what beats one that is wrong
  half the time.

**Consequences.** Two estimators to choose between, and a reader must pick
correctly --- mitigated by each docstring naming the other and the conditions.
The FFT estimator's bias is now documented rather than latent. Numbers in
ARCHITECTURE, "Primary clock, measured".

---

*Migrated 2026-12-21 from .claude/DECISIONS.md (introduced in commit a305a2036539). Body unchanged.*
