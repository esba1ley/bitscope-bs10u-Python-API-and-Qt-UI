---
date: 2026-10-14
author: esbailey
corrects: []
---

## 2026-10-14 — Final whole-branch review: seven findings fixed

A whole-branch review of the persistence-and-cursors work (above) found seven
more defects, none of them caught by the ten tasks' own reviews because each
one is invisible from inside the task that introduced it. Fixed in one pass on
`ft/esbailey/realtime-gui`.

**The one that matters most: a ghost log-transformed twice.** C-38.

**`format_si` prefixed decibels.** Spectrum levels are relative to the peak, so
the most-hovered region reads `-0.42 dB` as `"-420.0 mdB"` --- a category error,
prefixing a unit that is already logarithmic. `format_si` and `axis_readout`
gained `prefixed: bool = True`; `CursorOverlay` threads it per axis as
`x_prefixed`/`y_prefixed`, and the spectrum's Y axis is the one caller that
passes `False`.

**The hover index outlived the data it indexed.** `clear()` in all three views
dropped the curves and the trail but never `CursorOverlay`'s own search index,
so hovering a blank plot kept reporting a sample from before the clear ---
reachable in ordinary use once `push_settings` started clearing every view.
`SpectrumView.draw`'s "channel not captured" branch already cleared it;
`XYView.draw`'s `NEEDS_BOTH` branch did not. All three views and both branches
now call `overlay.set_curves([])` alongside their other clearing.

**`CursorOverlay.set_transform` was production-dead**, and its docstring did
not mention `retarget`, which exists specifically because calling
`set_transform` and then `set_positions` as two steps is C-36's bug. Deleted
rather than annotated: nothing called it, and every test that exercised it did
so with no cursor position yet held, so moving the same assertions onto
`retarget` changed nothing about what they prove.

**D-0025 asserted a non-regression it never checked.** "Fade off reproduces the
flat 0.25 exactly" compared the new opacity to its own default, not to what
`XYView._add_ghost` actually drew before persistence became configurable:
`alpha=40` *and* `setOpacity(0.25)` together, near 0.039. The new flat opacity
is about six times brighter. Likely the better choice --- 0.039 was barely
visible --- but the record is now amended to say so rather than to claim
otherwise.

**A pair can be stranded off screen.** `ScopeView` sets no initial view range,
so a pair ticked on before the first capture lands at 1/3 and 2/3 of whatever
default range pyqtgraph happens to hold; the first real capture then
auto-ranges the view to the data, and a pair placed under the old range can end
up nowhere near the new one, with no recovery but a manual zoom.
`CursorOverlay.set_curves` --- called on every redraw, after the view has had
its chance to auto-range --- now re-places a pair whose held positions fall
**entirely** outside the current range, and leaves alone a pair that is still
partly on screen.

**Small things, fixed together:** `ARCHITECTURE.md`'s "Displays" section
restated D-0025's snap/no-snap rationale almost verbatim; trimmed to the rule
plus a citation. `test_docs_consistency.py`'s stale-phrase list gained "The
persistence display follows", the phrase this milestone retired from two pages.
`SpectrumView.__init__` called `_apply_cursor_transform` directly and again
through `_apply_scale`; the direct call is gone.
`test_the_cursor_readout_is_in_volts_on_both_axes` enabled only `x_cursors`,
so its own `y_unit` claim went unchecked; it now enables both.

**Next:** unchanged --- M6, packaging and the published documentation.

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit c29e9a7988ba). Body unchanged.*
