---
date: 2026-09-13
author: esbailey
corrects: []
---

## 2026-09-13 — Phase 4: the converter window

The central question of the phase is settled, and the answer is clean: **there
are no discrete analog ranges.** `ConverterLo` and `ConverterHi` each select one
end of a continuous window through the *same* affine map. bitlib's four "ranges"
are host-side presets.

**The decomposition was the useful idea.** Phase 4 looked blocked on a voltage
reference we do not have. It is not: how the window *moves* with the registers
can be measured in generator-relative units, and the assumed amplitude cancels
because both ends inherit it equally. That separates a structural question
answerable today from a scale question that needs a multimeter. Worth
remembering as a general move --- when a measurement is blocked on calibration,
ask which parts of it are ratios.

**Two corrections during the fitting.** The first fit gave 8 % residuals on the
`Lo` side, which turned out to be points below the register's clamp being
included. Excluding them gave 0.30 %. Then the corrected model treated the clamp
as a hard step at 0.08, which mis-predicts by up to 0.5 V through the knee
region; setting the clamp at 0.1292, where the fitted line meets the measured
floor, keeps the model continuous and the worst error near 0.08 V. Neither was
visible without plotting the residuals against the register value.

**A real bug the tests caught.** `calibration_for` looked up constants by key,
but an unknown model carries the same keys with `None` values --- so it silently
built a calibration full of `None` instead of refusing. Now checked by value.
The fix also added `ConverterCalibration.is_absolute`, so anything converting to
volts can state that its scale is not traceable.

**What Phase 4 did not do.** Criterion 3, absolute accuracy, is recorded unmet.
Upstream's BS05 constants differ from ours by about 1 %, which is *inside* the
uncertainty from the assumed generator amplitude --- so the honest statement is
that the data is consistent with the two models sharing an analog scale and
cannot establish a difference either way. Claiming a BS10/BS05 difference here
would have been exactly the C-2 error again: reading a real number as evidence
for something it cannot distinguish.

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit 1dbf17955ebc). Body unchanged.*
