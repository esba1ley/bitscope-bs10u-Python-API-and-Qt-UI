---
date: 2026-09-13
author: esbailey
supersedes: []
superseded_by: []
---

## D-0013 — v1.0 is gated on both axes being traceable
**Status:** accepted · 2026-09-13

**Context.** Phase 5's remaining exit criterion is a `v1.0.0` tag. Everything
else is done: the API, the tests, the docs, and the 3.11/3.12/3.13 matrix. But
`Trace.volts_are_absolute` and `Trace.seconds_are_absolute` both report `False`
--- the voltage scale rests on an assumed generator amplitude and the time base
on a clock rate inherited from a BS05.

**Decision.** Do not tag `v1.0.0` until both report `True`. *Satisfied: both report `True` for unit 1 since 2026-09-20, volts to about ±0.5 % since 2026-12-21 (D-0036); v1.0.0 tagged 2026-12-21.*

**Rationale.** A 1.0 is a claim about fitness, and an instrument driver whose
volts and seconds are both explicitly uncalibrated does not meet it. The
alternative --- tagging now with the caveat documented --- puts the burden on
every future reader to notice a warning rather than on us to finish the work,
when the work is one bench session.

**Consequences.** The tag waits on hardware, not on code. Each axis needs one
measurement against a reference: a DC source read with a multimeter, and an
external frequency source. `spike/calibrate_absolute.py` reduces each to a
single command and prints the corrected constants, because in both cases the
model structure is already fitted and only a scalar is missing. Until then the
project stays on `develop` at 0.1.0 and the README states the position plainly.

---

*Migrated 2026-12-21 from .claude/DECISIONS.md (introduced in commit 313a4fb310b2). Body unchanged.*
