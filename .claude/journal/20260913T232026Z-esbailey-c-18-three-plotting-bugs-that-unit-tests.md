---
date: 2026-09-13
author: esbailey
corrects: []
---

### C-18 · Three plotting bugs that unit tests cannot see

M4 added the spectrum, waterfall and X/Y displays. Every unit test passed
throughout, and three of the displays were wrong in ways only visible by
looking at them.

**The log frequency axis was meaningless.** Ticks read 10\ :sup:`-227` through
10\ :sup:`173`, and the axis was labelled "frequency (e27Hz)". pyqtgraph's log
mode transforms the *data* to log10 --- `getData()` returned 2.0 to 5.0 for a
100 Hz to 100 kHz span --- and the axis then displays exponents. Asking it to
apply an automatic SI prefix to an exponent produces exactly that. The fix is
to give the axis no units and no prefix, and put "Hz" in the label text where
nothing can scale it.

**The peak marker was off-screen, and the readout still said the right thing.**
It was positioned with a raw frequency: x = 1000 on an axis running 2 to 5. The
number beside it was correct, so nothing looked broken --- the marker was
simply never where the eye expected. The frequency is now kept in hertz and
converted when the marker is placed, which also makes toggling the scale move
it correctly.

**The waterfall was mostly empty and upside down.** `WaterfallBuffer.image` is
always `depth` rows, newest *last*, with unfilled rows as `-inf` at the top.
The view sized its rectangle by the filled row count instead, so the mapping
was wrong; and with "captures ago" counting from the top, history ran from the
oldest end. Flipping the image and sizing by `depth`, with the view range
hiding the unfilled part, fixes both.

**What connects them.** All three are about the mapping between data and
screen, which is exactly what a unit test asserting "the curve has N points"
does not check. The tests that now cover them assert *relationships* a picture
would show: that the marker lies within the curve's own x-range, that the top
row of the image holds the most recent capture's peak, that the displayed y
range matches the number of filled rows.

**Lesson.** For a display, "the data reached the widget" and "the widget shows
the data correctly" are different claims, and only the first is easy to test.
The cheap discipline is to render one real screenshot per view and actually
look at it --- all three of these were obvious within seconds of doing that,
and none of them within an hour of writing assertions.

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit 6f6a5d9b2bc9). Body unchanged.*
