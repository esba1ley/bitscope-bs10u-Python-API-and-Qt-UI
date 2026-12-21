---
date: 2026-09-28
author: esbailey
corrects: []
---

## 2026-09-28 — The GUI was opening into the converter's knee

**Asked from the bench: "why does the GUI show negative voltage from the
single-sided signal generator signals?"** It should not be able to. The AWG
source is unipolar; nothing in it can go below ground.

The driver was innocent and the window was the culprit. Captured through three
windows back to back, the same 0 … 3.3 V sine reads:

| window | min | max | span | below 0 |
|---|---|---|---|---|
| (−5.21, 9.96) — what the GUI used | **−0.2471 V** | +3.1455 V | 3.3926 V | 312/2000 |
| (−1.0, 4.5) | −0.0010 V | +3.2969 V | 3.2979 V | 41/2000 |
| (0.0, 4.0) | +0.0117 V | +3.3047 V | 3.2930 V | 0/2000 |

The span is the tell: 2.9 % wide at the widest window, and the two knee-free
windows agreeing with each other to 0.5 %. This is the C-28 effect exactly —
the widest window's bottom sits in the converter's saturation knee, where the
affine model is a straight line through a curve — arriving through the GUI
because `ChannelPanel.set_limits` ended by calling `select_widest`. The panel's
own `-1 … +4.5 V` default was discarded the instant an instrument connected.

Confirmed against the real widget rather than inferred from the source:
`panel.window_v` reads `(-1.0, 4.5)` before `set_limits` and `(-5.21, 9.96)`
after. See C-34 for why the code read as though it were doing the opposite.

- `bitscope/gui/panels/channels.py`: `set_limits` bounds the window and stops.
  `setRange` already pulls an unreachable selection back inside, so the removed
  call was pure override. The **Widest** button is untouched and is now the only
  thing that selects the widest window. D-0024.
- `bitscope/gui/views/xy.py`: both axis labels were the string literals
  `"channel A (uncalibrated)"` and `"channel B (uncalibrated)"`, fixed at
  construction and never revisited — so the X/Y view called the scale
  untraceable however the traces were actually calibrated, while the
  time-domain view beside it said otherwise about the same capture. Each axis
  now follows **its own** channel: X is B alone and Y is A alone, so unlike the
  shared Y axis of the time-domain view there is nothing to be conservative
  about, and taking the merged answer would hide a good scale behind a bad one
  on an axis the bad one never touches (D-0022).
- `tests/test_gui_views.py::test_opening_bounds_the_controls_and_enables_them`
  asserted the window *value* while its name promised the *bounds*. It now
  checks the bounds it claims, plus that opening leaves the selection alone.

Verified on hardware through the widget itself: the same signal now reads
−0.0010 … +3.2969 V, span 3.2979. The 50 remaining samples below zero are
sub-millivolt noise straddling the ground rail, well inside the ~8 mV the zero
point moves with window and duration anyway.

**Then the figures, which were illustrating the defect.** All four GUI
screenshots in `docs/_static/` still carried the `(uncalibrated)` qualifiers
retired on 2026-09-20, and three showed the widest window — a grounded channel
B reading −0.287 V and the 3.3 V source measuring 3.393 V peak to peak, the
2.9 %-wide span above, sitting in the documentation as though it were normal.
One caption had been reduced to apologising for its own screenshot.

They were hand-shot, and nothing re-checks a photograph. `spike/shoot_gui_figures.py`
now drives the real window against the instrument and grabs it, so a re-shoot
differs only where the GUI does: the style and palette are pinned rather than
inherited from whatever theme the host is in, every view is cleared between
figures (the waterfall accumulates across runs, which is what had made "about
25 captures ago" false), and the grab happens while the run is live, as the
originals were. Re-shot: channel B reads 0.004 V, the X/Y axes read
`channel A (V)` and `channel B (V)`, and the source measures 3.300 V.

The status-bar badge's tooltip went the same way — it named the 2026-09 causes,
an assumed generator amplitude and an inherited sample clock, and went on naming
them after both were measured and the badge had stopped appearing at all. It now
describes the condition rather than a particular afternoon's reason for it.

**Next:** unchanged — a scoped re-review and merge.

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit 32c2c640534d). Body unchanged.*
