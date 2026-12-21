---
date: 2026-12-19
author: esbailey
corrects: []
---

### C-45 · A trigger probe whose trigger could not fire

**What happened.** `spike/probe_logic.py trigger` wrote `TriggerIntro` and
`TriggerOutro` from a `--filter` option defaulting to 0. The vendor page says
the outro "must be one or more". All 16 `TriggerLogic`/`TriggerMask`/
`SpockOption` combinations ended `Auto`, which read at first as "the logic
trigger does not work in any encoding". The `rates` probe then inherited a
mask of `0x00`, which never matches the bench pattern, so its LogicShot rows
measured only the pre-trigger rate.

**How it surfaced.** Sixteen timeouts in sixteen combinations is not a
pattern a real encoding produces; the vendor's trigger section was reread
before any conclusion was drawn. Rerun with a filter of 2, four combinations
fired and the rest failed exactly as the mask's polarity predicts.

**The fix.** `--filter` defaults to 2, with a comment saying why 0 is wrong;
`rates` now triggers on L0 rising.

**The reusable part.** A probe that can only time out tests the probe, not
the device. When every case fails the same way, suspect the shared setup
first. And a measurement in a mode whose behaviour depends on the trigger is
valid only when the trigger fired: check the cause before the number.

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit c9f87454b71e). Body unchanged.*
