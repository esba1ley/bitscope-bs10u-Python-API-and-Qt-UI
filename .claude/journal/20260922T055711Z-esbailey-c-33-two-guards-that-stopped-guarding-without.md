---
date: 2026-09-22
author: esbailey
corrects: []
---

### C-33 · Two guards that stopped guarding, without failing

Both survived the per-channel split green, and both had stopped testing what
their docstrings said.

`tests/test_gui_acquisition.py` set `FakeCalibration.is_absolute = False`
*and* `FakeScope.volts_are_absolute = False`. The change under test was one
line moving the worker from the first to the second. With both stand-ins
answering `False`, reverting that line left the suite green: the assertion
could not tell the two apart.

`tests/test_gui_panels.py` guarded against "the UI offers a window the driver
rejects" — a defect found on hardware. It built the limit from the raw
converter window and asserted acceptance with `cal.settings_for`. After
D-0022 the limit is `Scope.widest_window_v` (the intersection over the
channels) and acceptance is `Scope.capture`'s union over the captured ones.
Neither half was production any more; the test validated a pipeline that no
longer existed.

**The shape.** A test that passes both before and after the change it exists to
pin is not a weak test, it is not a test. Fake values are part of the
contract: when a behaviour change makes two sources of a value differ, the
stand-in has to differ too, or the assertion silently stops asking anything.
Both are now pinned by deliberately *disagreeing* fakes, with a comment saying
why they disagree so the next reader does not tidy them back into agreement.

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit eb4d57cbc6d0). Body unchanged.*
