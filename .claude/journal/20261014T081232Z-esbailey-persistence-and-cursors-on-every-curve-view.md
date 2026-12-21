---
date: 2026-10-14
author: esbailey
corrects: []
---

## 2026-10-14 — Persistence and cursors on every curve view

**M5 at last.** `PLAN.md` had been carrying "persistence display" since
2026-09-13 with D-0015 already deciding how it should be drawn — overlaid lines
at low opacity, not a density heatmap — while the only persistence in the
program was `XYView`'s, with `GHOSTS = 24` and an opacity of 0.25 baked into the
source and reachable from nothing. The scope view, where a glitch that fires
once in fifty captures is exactly what you want a trail for, had none. Cursors
were added to the same milestone from the bench (2026-09-28): no view could
answer "what is the value *there*", and both features want the same place, a
control row beside the plot.

Built as four modules rather than the two the design named, because the design
promised that the opacity law and the readout formatting would be "tested
without Qt" and `persistence.py` and `cursors.py` both import pyqtgraph.
`views/fade.py` and `views/readout.py` hold the arithmetic and import no Qt at
all; the opacity curve, the SI formatting and the pixel-space nearest-sample
search are tested as functions. What that bought is visible in the suite: the
nearest-sample search is pinned against two overlapping channels and an
anisotropically zoomed view without a plot existing.

The shape is in `ARCHITECTURE.md` under "Displays" and the two choices that had
real alternatives are D-0025. In short: each view owns its trail and its
overlay, the trail stores **frames** rather than curves so a depth means the
same thing with one channel or two, and the fade is exponential by half-life so
that changing the depth does not re-scale the brightness of everything already
on screen.

**Four defects the review found, and none of them failed a test.** Each is worth
its line because each is a different way of being invisible:

- A ghost painted *over* the live curve. Every pyqtgraph item defaults to
  `zValue` 0, so the trail stacked in insertion order — newest ghost on top of
  the trace it exists to frame — contradicting the design and `persistence.py`'s
  own docstring, which says "behind". One `setZValue(-1)`.
- The hover readout was never connected. `CursorOverlay.hover_text` existed, and
  the search index behind it was built and rebuilt on every capture, and nothing
  anywhere connected `sigMouseMoved`. No task in the plan had owned the wiring,
  so each assumed another had. All three views now connect it, and the cursor
  readout and the hover readout share one label joined by a separator rather
  than each wiping the other's text.
- `test_the_xy_readout_has_no_reciprocal` passed with the overlay disconnected,
  because an empty readout also contains no `1/Δ`. It now requires a `Δ` to be
  present before asserting what is absent — the same shape as C-33, a test that
  cannot fail for the reason it exists.
- A one-shot `autoRange()` added to `XYView` to satisfy a test fixture, blaming
  a cause its own evidence refuted. C-35.

**And one the review walked past twice.** Toggling the spectrum's log axis with
cursors enabled raised `OverflowError` on every transition, and the suite stayed
green through six tests and a full review, because the exception was raised
inside a Qt signal handler. It surfaced only from driving the control by hand
with `sys.excepthook` installed. C-36.

**Clearing, which turned out to be the point.** `MainWindow.push_settings` had
never cleared anything — harmless with one live trace, actively misleading with
a trail, since frames captured at another timebase are drawn at a different
scale from the live one and nothing on screen says so. It now clears every view.
What it cannot catch is a capture already in flight: the worker reads the
settings once and then blocks, so one frame at the old scale lands after the
clear and becomes one ghost that ages out on its own. Fixing that needs a
settings generation stamped onto each capture and checked by the views, which
moves the `traceReady` contract all four views depend on. Left in, and written
down in `PLAN.md`'s M5 outcome and in `docs/gui.rst`, rather than left to be
rediscovered.

**Then the figures, re-shot against the instrument.** All four showed a window
with no second control row, and the X/Y figure still showed the old single
`Persist` checkbox. `spike/shoot_gui_figures.py` grew a `persistence` field so
the X/Y shot runs with a full 24-frame fading trail. The result is honest and
slightly surprising: with channel B grounded the figure does not move, so the
trail lies on top of itself and shows as the *width* of the line — a saturated
core with pale pixels either side, which is the noise on the grounded channel
made visible. That is persistence doing exactly its job on the least dramatic
signal available, and the caption now says so. The second control row is
unclipped and legible at both 1200x700 and 1500x900, which retires the layout
risk the design flagged.

**Adding the four new modules to `docs/api/gui.rst` cost four docstring fixes**,
all found by the nitpicky build rather than by reading: numpydoc splits a type
like `sequence of (str, ndarray, ndarray)` into tokens and then tries to resolve
`(str`; a colon inside a module constant's `#:` comment makes numpydoc read
everything before it as a name and everything after as a type; and two roles
pointed at things that are not documented — `:data:` at a builtin exception and
`:meth:` at a private method. `pyqtgraph.PlotItem` joins the explicit
`nitpick_ignore` list, which is how this repository handles a library that
publishes no inventory.

Green across 3.11/3.12/3.13, the hardware tier, the GUI tier and the GUI
hardware tier; `make -C docs strict` warning-free.

**Next:** M6 — packaging and the published documentation.

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit 3b345bb22346). Body unchanged.*
