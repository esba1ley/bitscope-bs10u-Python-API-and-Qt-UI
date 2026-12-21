---
date: 2026-11-15
author: esbailey
corrects: []
---

### C-41 · A test that compared a value with its own definition

**What happened.** The plan specified the hardware absolute-flag test as
`calibration_for(model).is_absolute == model.constants["converter_scale_v"].trusted`.
`ConverterCalibration.is_absolute` *is* `converter_scale_v.trusted`
(`calibrate.py`, `calibration_for`), so the assertion compared an expression
with itself. It would pass with the units file selected, without it, against
the wrong file, or with the resolution code broken in either direction ---
exactly the cases the Phase 8 hardware run exists to tell apart. It was
written into the plan, implemented as written, and committed (`5a5e6a6`).

**How it surfaced.** The task's review read the assertion against the
definition of the thing it asserted. Nothing executed could have caught it:
a test that cannot fail never goes red.

**The fix** (`7941662`). The expectation is computed independently of the
model: the unit's serial is taken from port enumeration, its entry looked up in
`load_units()`, and the flag must be `True` exactly when that entry's
`converter_scale_v` is trusted; `model.serial` must also match. Since even that
agrees with a wrong-but-consistent units file, the bench runs pass
`--expect-absolute yes|no`, an operand from outside the code entirely.
A second review found the fix still covered only the converter's flag while
the docs said "the flags"; it was extended to the clock and each channel's
volts, each derived from the file by restated rules (`8b29c2c`).

**The reusable part.** For every assertion, ask where its expected value comes
from. If it is derived through the same code path as the actual value, the
test checks only that the code agrees with itself. Expected values come from an
independent source --- a fixture frozen before the change, the file read
another way, or the person running the test. Same family as C-17, where a
test asserted a flag the call under test had just written.

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit f38a28909376). Body unchanged.*
