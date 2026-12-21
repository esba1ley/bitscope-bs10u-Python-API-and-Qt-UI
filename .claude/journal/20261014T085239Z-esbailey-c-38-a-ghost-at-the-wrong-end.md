---
date: 2026-10-14
author: esbailey
corrects: []
---

### C-38 · A ghost at the wrong end of the axis, because a getter returns two different things

`SpectrumView.draw` demoted the previous curve to a ghost with
`self._curve.getData()`. That is wrong whenever the plot is in log mode, which
is this view's default: `PlotDataItem.getData()` returns the **display**
dataset, already `log10(f)`, and `PlotItem.addItem` applies the plot's log
mode to every new item it is given --- including a ghost built from
`plot.plot(xs, ys)`. The ghost's already-logged x values got logged a second
time.

Measured: a live curve at `[100, 200, 300, 400]` Hz displays at
`[2, 2.301, 2.477, 2.602]`. Pushed through `getData()` and re-plotted, the
ghost's own display values came out `[0.301, 0.362, 0.394, 0.415]` --- three to
four decades below where the live curve actually was. Every ghost on this view
collapsed into the low-frequency corner, silently, because nothing on screen
says a ghost is at the wrong scale; it just looks like a trail that happens to
sit in the corner.

**Why it passed its own task's review.** `getData()` and
`getOriginalDataset()` are both public, both return `(x, y)`, and only one of
them is safe to feed back into `plot.plot()` under a transform the caller does
not control. Nothing about the call site looks wrong; it looks exactly like
the equivalent line in `ScopeView` and `XYView`, which happen to be correct
only because neither enables a pyqtgraph axis transform. The three regression
tests that existed for this view's trail (`test_changing_the_channel_drops_the_trail`
and friends) all asserted `trail.frames`, a count that is identical whether the
ghosts are in the right place or not.

**The belief that excused the `trail.clear()` beside it was also false.** A
comment reasoned that the trail had to be cleared on a scale toggle because
"pyqtgraph does not re-transform existing data." It does:
`PlotItem.setLogMode` walks every item on the plot and re-maps it, so a trail
left in place under a toggle would in fact land at the correct new positions.
Clearing it anyway is still the right call, but for a different reason: a
trail captured under the other axis is confusing sitting behind a live trace
in this one, not incorrect.

**The fix and the reusable part.** `getOriginalDataset()` throughout, which
returns the data as given regardless of the plot's own transform. Applied to
`ScopeView` and `XYView` too, even though `getData()` is harmless there today
--- the alternative was a comment at each explaining why it was safe, which is
a debt the next person to add a log option there inherits either way. The
general shape: a getter whose two names both sound like "the data" but answer
different questions is a trap for exactly the call site that reuses a pattern
from a sibling view without re-deriving which one applies.

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit c29e9a7988ba). Body unchanged.*
