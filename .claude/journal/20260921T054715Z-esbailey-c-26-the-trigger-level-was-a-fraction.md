---
date: 2026-09-21
author: esbailey
corrects: []
---

### C-26 · The trigger level was a fraction of the wrong thing

Found by a test that failed for the right reason after being fixed for the
wrong one (C-25). `Scope.capture` normalised `trigger_level_v` against the
**selected capture window**; the hardware comparator reads `TriggerLevel` as a
fraction of the **converter's full range**. Different denominators, so the
trigger fired at the wrong voltage in every window but one.

The user-visible symptom was not a wrong number. It was **silence**: with a
`(-1, 4.5)` window, any requested level outside roughly 1.27–2.25 V put the
threshold outside the signal entirely, the capture never triggered, and it fell
back to its timeout. In the GUI that looks like "the trigger doesn't work
sometimes", which is the hardest kind of bug to report and the easiest to blame
on the instrument.

**The fix was one line, and the right function already existed.**
`ConverterCalibration.volts_to_register` is exactly the inverse of the map the
comparator applies, and was already used for `ConverterLo`/`ConverterHi` — the
same conversion, four lines away, done correctly. The comment above the wrong
line confidently stated the wrong model: *"The comparator threshold is a
fraction of the selected window."* A comment asserting a hardware behaviour
nobody measured is worse than no comment; it stops the next reader looking.

**Confirmed by prediction, not by patching.** Before changing anything, the
suspected model was used to *predict* the measured thresholds — all four points
to within 0.03 V. Fixing a bug you can only describe is a guess; fixing one you
can predict is a diagnosis.

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit a305a2036539). Body unchanged.*
