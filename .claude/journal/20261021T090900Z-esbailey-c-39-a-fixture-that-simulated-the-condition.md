---
date: 2026-10-21
author: esbailey
corrects: []
---

### C-39 · A fixture that simulated the condition tested something else

The cursor overlay re-places a pair the view has stranded --- ticked on before
any data, placed against a default range, then left off screen when the first
capture auto-ranges. Its test built that state with `setXRange`, and passed.

Two things were wrong with it, and the second was only visible from outside.

`setXRange` **switches auto-range off**, which is also how pyqtgraph records
that the *operator* zoomed. So the fixture's "the view re-ranged itself" and a
real "the user zoomed somewhere else" were the same state, and the overlay
could not tell them apart --- it re-placed a cursor the operator had
deliberately parked, on every captured frame. That is the rule the drag cursors
already keep by refusing to snap to samples: they go exactly where they are
put. The gate is one line, `view.autoRangeEnabled()`, with the wrinkle that it
reports `True`, `False` **or a float** --- the auto-range fraction --- so it
must be tested for truthiness rather than compared to `True`.

Adding that gate then broke the recovery in the real view, which is how the
second defect surfaced. A pair ticked on before any data sits either side of
zero, and the first capture shrinks the view to microseconds *between* the two
lines. Neither is visible, but neither is "entirely outside" in the sense the
code tested --- they bracket the view. The fixture had only ever produced a
pair shifted wholly to one side, so it could not see the case the real view
produces every time. The condition is "neither line is visible", not "both on
the same side".

**The reusable part.** A fixture that *simulates* a condition can establish a
different state from the one the real path produces, and then the test passes
for a reason unconnected to the behaviour. Both defects here were invisible to
a green test and obvious within minutes of driving `ScopeView` end to end.
When a test builds its own version of a state the application creates by
itself, that difference is where the bug lives. Related: C-33, where two guards
had stopped discriminating without failing.

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit f49695f55436). Body unchanged.*
