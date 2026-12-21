---
date: 2026-09-29
author: esbailey
supersedes: []
superseded_by: []
---

## D-0024 — The GUI opens on a usable window, not the widest one

**Status:** Accepted

**Context:** `ChannelPanel.set_limits` ended by calling `select_widest`, so
connecting an instrument replaced the panel's own `-1 … +4.5 V` default with the
widest window the device can reach. That window's bottom sits in the converter's
saturation knee, where the affine model in `ConverterCalibration` is a straight
line through a curve — the case ARCHITECTURE records under "Converter
saturation" and CLAUDE.md summarises as "never calibrate at the widest input
window". The GUI was therefore opting every fresh session into the least
accurate setting the instrument offers, without saying so. Reading a unipolar
0 … 3.3 V source through it, the displayed trace ran −0.247 … +3.146 V: a signal
that cannot go below ground, shown going a quarter of a volt below ground, with
its span 2.9 % wide.

**Decision:** `set_limits` bounds the window and nothing else. The spin boxes'
`setRange` still pulls a selection that has become unreachable back inside,
which is the only adjustment connecting justifies. Reaching the widest window
stays available through the **Widest** button, which is now the only thing that
selects it.

**Consequences:** The default view is accurate to the ~2 % the voltage reference
contributes rather than to 5 %, and a unipolar signal reads as unipolar. It can
clip: the default window is narrower than the device's range, so a signal
outside `-1 … +4.5 V` is flat-topped until the user widens it. That is the
intended trade — clipping is visible and self-explaining, whereas a 0.15 V shift
is neither, and it took bench measurement against a known source to notice.

Rejected: keeping the widest default and correcting for the knee in
`ConverterCalibration`. The knee is a curve; modelling it means a second fit and
a second set of measured constants, for a window whose resolution is the
coarsest available anyway. Also rejected: warning in the UI while leaving the
default alone — a warning that fires on every connect is one nobody reads.

---

*Migrated 2026-12-21 from .claude/DECISIONS.md (introduced in commit a0ebfe8ef8c6). Body unchanged.*
