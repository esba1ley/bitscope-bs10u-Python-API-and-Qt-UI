---
date: 2026-09-13
author: esbailey
corrects: []
---

### C-15 · A user-interface limit that rounded the wrong way

**Symptom.** The first run of the finished M3 window failed on its first
capture, and the run stopped:

```
capture failed: 9.96 V needs ConverterHi 0.950, above the usable maximum 0.95;
the top of the range is 9.96 V
```

The error names 9.96 V twice, which reads like the driver contradicting itself.

**First hypothesis, wrong.** That `Scope.widest_window_v` and
`ConverterCalibration.settings_for` disagreed --- that feeding the advertised
widest window straight back in was rejected by a few ULPs of floating point.
That would have been a real driver defect. Checking it took four lines and
showed the round-trip is exact: `volts_to_register(register_to_volts(hi_max))`
lands *below* `hi_max`, not above.

**Actual cause.** The device's top of range is 9.9555 V. The window control is
a `QDoubleSpinBox` showing two decimals, and setting its range rounds to the
**nearest** hundredth --- so the maximum became 9.96 V, a value the device
cannot select. The interface offered it, the user's click took it, and the
driver correctly refused. The error's second "9.96 V" was the driver rounding
9.9555 for display, which is why it read as self-contradictory.

**Fix.** Limits taken from the instrument are rounded *inwards* to the
precision the control displays. The first attempt divided by the step and took
a floor or ceiling, which is not safe either: `-5.22 / 0.01` is
`-521.9999999999999` in binary, so the ceiling moved the lower limit by a whole
cent. Rounding to the displayed precision and stepping back inside only if that
landed outside is exact for values already at that precision.

**Lessons.**

- *Rounding a displayed limit must never widen it.* Anywhere a UI shows fewer
  digits than the underlying bound has, the direction of rounding is a
  correctness question, not a presentation one.
- *An error naming the same number twice is a formatting coincidence, not a
  contradiction.* It sent the first hypothesis at the driver instead of the
  control that produced the value.
- *Check the cheap hypothesis before acting on it.* Believing the round-trip
  story would have meant loosening a bounds check in the driver --- weakening a
  correct guard to accommodate a bug somewhere else entirely.

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit bd5c597e3dd1). Body unchanged.*
