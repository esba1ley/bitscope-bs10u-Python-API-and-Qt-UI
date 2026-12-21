---
date: 2026-10-14
author: esbailey
supersedes: []
superseded_by: []
---

## D-0025 — Persistence lives per view, and fades by half-life

**Status:** Accepted · 2026-10-14

**Context:** `XYView` had persistence with its depth and opacity baked into the
source --- `GHOSTS = 24` and a flat 0.25, neither reachable from the UI --- and
the scope view, where jitter and a glitch that fires once in fifty captures are
exactly what a trail is for, had none. Putting it on all three curve views
raised two questions with real alternatives: where the controls live, and how
the trail fades. Cursors were added to the same milestone at the bench owner's
request (2026-09-28) because they land in the same place: each view's control
bar.

**Decision:** Each curve view owns its own `PersistenceTrail` and
`CursorOverlay` and carries their controls in a second row of its own control
bar. The trail fades exponentially, by a **half-life in captures**, rather than
as a linear ramp to zero across the depth.

**Consequences:** The depth and the fade rate become independent. A half-life
says how fast a trace dims however many are kept, whereas a ramp is defined over
the whole trail, so changing the depth would re-scale the brightness of
everything already on screen --- a control that silently reaches into a
measurement already being looked at. The cost is that the curve asymptotes: the
oldest frame is never quite invisible, and what removes it is the depth. Fade
*off* sets every ghost to the flat 0.25.

**Amendment (2026-10-14).** The sentence above originally continued "...so the
display this replaced is still reachable", comparing the new flat opacity only
to its own default rather than to what `XYView._add_ghost` actually drew
before persistence became configurable: `pg.mkPen(..., alpha=40)` *and*
`setOpacity(0.25)` together, an effective opacity near 0.039
(`(40 / 255) * 0.25`). Fade off is about six times brighter than that, not a
reproduction of it. The brighter trail is almost certainly the better choice
--- 0.039 was barely visible --- but the record must not assert a
non-regression that was never checked.

Nothing went into `ThrottledView`, which stays a small contract that does not
import pyqtgraph --- the waterfall would otherwise inherit machinery it must not
use. **Rejected: a single shared persistence panel in the side column.** It
contradicts the per-view control bars every other display uses, would fight the
column's 300 px fixed width, and would have to name which view it was acting on;
the control belongs beside the plot it changes.

**Persistence and cursors were both kept off the waterfall** (2026-09-28, bench
owner). It is already a history display, so a trail there would stack a history
on a history, and its data is an image rather than a curve, so a cursor on it
needs a second implementation against pixels. Recorded here rather than left as
an omission; `PLAN.md`'s M5 outcome carries it as a criterion deliberately unmet.

**The drag cursors never snap to samples and the hover readout always does**,
which is one rule, not two. A cursor is the operator's instrument placed
deliberately: snapping would quantise the measurement to the sample grid and
make Δ a function of the sample rate, so the same gap between the same two
features would read differently at 2 MSa/s and at 200 kSa/s. Hover is the
opposite --- it names a measurement that was actually taken, so it must land on
one. **Rejected: snap-to-curve drag cursors**, the familiar behaviour on some
bench scopes, for that reason. The two readouts share one label, joined by a
separator, rather than occupying two: a view has one thing to say about where
the pointer and the cursors are, and two labels would compete for the same
glance.

---

*Migrated 2026-12-21 from .claude/DECISIONS.md (introduced in commit ec0de1400221). Body unchanged.*
