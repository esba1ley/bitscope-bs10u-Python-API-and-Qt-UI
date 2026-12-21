---
date: 2026-12-19
author: esbailey
corrects: []
---

### C-46 · Timed-out shot captures were labelled with a rate they never had

**What happened.** C-30 established that shot modes sample the pre-trigger
region at a fixed rate and the post-trigger region at the requested one, and
`capture` reported both. It did so only for captures that triggered. For one
that timed out it reported the requested rate for the whole record. The device
never leaves its pre-trigger clock without a trigger, so the record was really
uniform at `primary_clock / 8`. The time axis came out 1.6--4x too short, and
`uniform_span` handed analysis the whole record at the wrong rate. A 50 kHz
tone read 100 kHz at 10 MSa/s.

**How it surfaced.** A logic probe that never triggered found LogicShot
uniformly at its pre-trigger rate (C-45). That raised the analog question,
and one untriggered AnalogShot capture answered it. No test covered a shot
capture ending `Auto`: C-30's tests all triggered, because the behaviour being
fixed then was the one after the trigger.

**The fix.** `capture` reports an `Auto` shot capture as uniform at the
pre-trigger rate. `time_axis` and `uniform_span` needed no change.

**The reusable part.** A behaviour discovered on the triggered path was
assumed on the untriggered path rather than measured there. When a fix
depends on how a capture ended, test every way it can end. `Stop` is still
unmeasured.

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit b395bd56ef51). Body unchanged.*
