---
date: 2026-09-13
author: esbailey
supersedes: []
superseded_by: []
---

## D-0015 — The persistence display draws lines, not a density heatmap
**Status:** accepted · 2026-09-13

**Context.** D-0014 planned the persistence display as a 2D density histogram
(`PersistenceAccumulator`) rendered as a heatmap. Producing the documentation
figures for it exposed what that costs in practice.

A histogram's fidelity depends on how its grid resolution compares with the
sample rate, and the comparison changes as the operator zooms. Two defects both
traced to that single coupling:

- Time was clipped to the window like voltage was, so a trace longer than the
  view piled 96 % of its samples into two edge columns. Since `normalised()`
  divides by the grid maximum, the real data rendered below 1 % brightness ---
  a black image.
- Spans were joined on the voltage axis but not the time axis, so zooming in
  until the grid outresolved the sample rate broke each trace into vertical
  stripes with gaps between them.

**Decision.** Draw every capture as a **line at low opacity** and let them
accumulate optically. Both approaches make brightness mean frequency of
occurrence; the line overlay keeps each capture continuous at any zoom, with no
dependence on grid geometry at all.

**Consequences.**

- `PersistenceAccumulator` stays in `bitscope/analysis.py`. Both defects above
  are fixed and covered by tests, and it remains the right tool when a *numeric*
  density is wanted rather than a picture. It is no longer what M5 renders.
- M5 becomes a line-overlay view with a configurable capture depth and opacity,
  which is also simpler: pyqtgraph draws N `PlotDataItem`s with alpha directly.
- The documentation figure is a line overlay, generated from real captures with
  the generator dithered +/-5 % in frequency and amplitude --- a static signal
  demonstrates nothing, since a persistence display exists to show variability.

---

*Migrated 2026-12-21 from .claude/DECISIONS.md (introduced in commit 1e1d37e40bfb). Body unchanged.*
