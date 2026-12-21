# View persistence and cursors — design

**Status:** implemented · 2026-10-14 --- superseded by D-0025 and by
`ARCHITECTURE.md` under "Displays", which carry what is now true. Kept for the
cost measurements below, which nothing else records in full.
**Milestone:** M5 (`PLAN.md`), extended with cursors
**Supersedes nothing.** Implements D-0015's rendering choice and generalises the
ad-hoc persistence `XYView` already carries.

## Problem

Two capabilities the views are missing, requested together because they land in
the same place — each curve view's control bar.

**Persistence.** `XYView` alone overlays past figures, and does it with values
baked into the source: `GHOSTS = 24` and an opacity of 0.25, neither reachable
from the UI. The scope view, where persistence is most useful — jitter, drift
and intermittent glitches are invisible in a single trace and obvious in fifty
— has none. `PLAN.md` M5 has been waiting on this since 2026-09-13, and D-0015
already settled the rendering: overlaid lines at low opacity, *not* a density
heatmap.

**Cursors.** No view can answer "what is the value there". The spectrum reports
its peak frequency and nothing else; the scope reports Vpp, mean, RMS and
frequency over the whole record, with no way to interrogate a point or measure
between two.

## Scope

**In:** `ScopeView`, `SpectrumView`, `XYView` — the three curve views. Both
features, on all three.

**Out:** `WaterfallView`. It is already a history display, so persistence on it
would stack a history on a history; and its data is an image rather than a
curve, so cursors there would need a second implementation. Excluded
deliberately, on the bench owner's call (2026-09-28), not as an oversight.

**Out:** cursor presets and saving cursor positions between sessions. YAGNI
until the cursors have been used at the bench. Snap-to-curve drag cursors are
not merely deferred but rejected; see "Cursors" below.

## Design

### Components

Four new units. The two helpers know nothing about which view owns them, which
is what makes them testable without constructing a view.

#### `bitscope/gui/views/persistence.py`

```python
class PersistenceTrail:
    """The fading trail of past frames behind one plot's live curves."""

    def __init__(self, plot: pg.PlotItem) -> None: ...

    def configure(self, *, depth: int, fade: bool, half_life: float) -> None:
        """Set the trail's length and how fast it fades. Restyles in place."""

    def push(self, items: Sequence[tuple[ArrayLike, ArrayLike, str]]) -> None:
        """Demote one frame to a ghost. Each item is (x, y, colour)."""

    def clear(self) -> None:
        """Drop the whole trail."""

    @property
    def frames(self) -> int:
        """How many frames are currently held."""
```

A *frame* is whatever the view considers one capture's worth of curves: one per
channel for the scope, one for the spectrum, one for X/Y. The trail stores
frames, not curves, so `depth` means the same thing in every view and trimming
never leaves half a frame behind.

#### `bitscope/gui/views/cursors.py`

```python
class CursorOverlay(QObject):
    """Two draggable cursors per axis, plus a hover readout, over one plot."""

    readoutChanged = Signal(str)

    def __init__(self, plot: pg.PlotItem, *, x_format, y_format,
                 reciprocal: bool = False) -> None: ...

    def set_enabled(self, *, x: bool | None = None, y: bool | None = None) -> None:
        """Show or hide each axis's pair."""

    def set_curves(self, curves: Sequence[tuple[str, ArrayLike, ArrayLike]]) -> None:
        """Tell the overlay what data is on screen, for the hover snap."""

    def set_transform(self, to_plot, from_plot) -> None:
        """Coordinate conversion, for an axis whose data pyqtgraph transforms."""
```

`x_format` and `y_format` are callables turning a value into a string with
units, so each view names its own axes without the overlay knowing about volts,
seconds or hertz. `reciprocal=True` adds a `1/Δx` term to the readout.

#### `bitscope/gui/views/controls.py` (existing file)

Two widgets, beside the existing `FrequencyRange`:

- `PersistenceControls` — `Persist ☐ · Depth [24] · Fade ☐ · Half-life [8]`.
  Emits `changed`. The depth and half-life boxes are disabled while `Persist`
  is off, and half-life while `Fade` is off, so the controls say what they do.
- `CursorControls` — `Cursors: X ☐ Y ☐` and the readout label. Emits `changed`.

### Layout

Each of the three views gains a **second control row**: the existing controls
stay in row 1, persistence and cursors go in row 2 with the readout
right-aligned. `SpectrumView`'s single row already carries Channel, Method, Log,
Range and Peak; six more widgets on it would overflow well before the 1500 px
the documentation figures are shot at.

`ScopeView` has no control bar at all today and gains its first.

### Fade

```
opacity(age) = 0.5 * 0.5 ** (age / half_life)      # fade on
opacity(age) = 0.25                                 # fade off
```

`age` counts captures since that frame was live. Exponential rather than a
linear ramp to zero so that **depth and fade stay independent**: with a linear
ramp the falloff is defined over the whole trail, so changing the depth
rescales the brightness of everything already on screen. With a half-life,
changing the depth only changes where the trail is cut off.

Fade *off* reproduces today's flat 0.25 exactly, so `XYView` looks unchanged
until fade is switched on.

| control | range | default | rationale |
|---|---|---|---|
| Depth | 2–200 frames | 24 | 24 is `XYView.GHOSTS` today; 200 is affordable (below) |
| Half-life | 1–100 captures | 8 | ~3 % brightness by frame 40 — a bright core, a faint trail |

### Clearing the trail

A trail drawn at one timebase and left on screen under another is not merely
stale, it is wrong: the ghosts are at a different scale from the live trace and
nothing on screen says so. The trail is therefore dropped whenever the data's
meaning changes:

- **acquisition settings change** — `MainWindow.push_settings` (`app.py:212`)
  gains a `view.clear()` over every view. It does not clear anything today;
  harmless with one live trace, misleading with a trail.
- **the spectrum's own channel or method changes** — a Welch PSD of channel B
  behind an FFT of channel A is meaningless.
- **the view is cleared** for any existing reason (`ThrottledView.clear`).

Changing depth, fade or half-life restyles in place and does *not* clear:
adjusting the look of a trail should not destroy it.

### Cursors

Four `InfiniteLine`s per plot — X1, X2 vertical; Y1, Y2 horizontal — each
`movable=True`, each pair independently toggled. They are positioned at 1/3 and
2/3 of the visible range when first shown, so both are on screen and distinct.

**The drag cursors are continuous and never snap to samples** (decided
2026-09-28). They are the operator's instrument, placed deliberately; snapping
would quantise a measurement to the sample grid and silently move a line away
from where it was put. It would also make Δ depend on the sample rate rather
than on the two positions chosen, so the same gap between the same two features
would read differently at 2 MSa/s and at 200 kSa/s.

A free cursor can therefore resolve finer than the sample interval, which is
correct: the operator is measuring between features, not counting samples. This
is the opposite rule from the hover readout below, and deliberately so — hover
*inspects* the data and so must land on a real sample, while the cursors
*measure* the plane and so must go exactly where they are put.

The readout is one line, built from whichever pairs are enabled:

```
X  210.0 µs   710.0 µs   Δ 500.0 µs   1/Δ 2.000 kHz
Y  412.0 mV   3.298 V   Δ 2.886 V
```

Values take their SI prefix, so a sub-unit reading shows as 412.0 mV rather
than 0.412 V — which is what a bench scope shows, and what makes a readout
legible across the five decades this instrument spans.

`1/Δ` appears on the scope only, where the x axis is time and the reciprocal is
a frequency. On the spectrum's frequency axis and X/Y's voltage axis it is
meaningless and is omitted.

**Hover** reports the nearest sample to the pointer across every curve on
screen, named by channel:

```
CHA  0.42 ms  1.804 V
```

Nearest is computed in *pixel* space, not data space — the axes have different
units and wildly different magnitudes, so a data-space distance would be
dominated by whichever axis happens to carry the larger numbers and would snap
to the wrong point whenever the view is zoomed.

### The log-mode conversion

`SpectrumView` runs `plot.setLogMode(x=True)` by default, and **pyqtgraph
transforms the data, not just the axis** — a cursor sitting over a 3 kHz peak
reports `value() == 3.477`. `_place_marker` (`spectrum.py:156`) already solves
this in one direction by keeping the peak in hertz and converting at the plot
boundary; `CursorOverlay` needs it in both, which is what `set_transform`
provides. Without it the readout confidently reports 3.5 Hz for a 3 kHz tone.

This is JOURNAL C-18, which has already cost time once.

### Ghosts and the legend

`plot.plot(name=...)` registers a legend entry. `ScopeView` has a legend, so a
ghost created with a name would add one entry per ghost — twenty-four "CHA"
rows. Ghosts are created without a name. A test asserts the legend's size is
unchanged after a trail fills.

## Cost

Measured 2026-09-28, native Qt platform with `repaint()` forcing rasterisation,
2 channels, 25 frames per point:

| depth | 2 000 points | 12 000 points |
|---|---|---|
| 0 | 2.7 ms | 3.1 ms |
| 8 | 3.1 ms | 6.1 ms |
| 24 | 3.6 ms | 6.9 ms |
| 64 | 3.4 ms | 7.0 ms |
| 128 | 3.4 ms | 7.1 ms |

Against a 33 ms budget at 30 Hz. The cost is in *having* a trail (0→8), not in
its depth — pyqtgraph does not re-tessellate a `PlotDataItem` whose data has
not changed, so an old ghost costs a composite and nothing else. A 200-frame
ceiling is therefore affordable, and the ceiling is set by memory
(200 × 12 000 × 2 channels × 8 bytes ≈ 38 MB per axis array) rather than by
frame time.

The same measurement offscreen gave results within 0.5 ms, but offscreen was
not trusted on its own: it can skip rasterisation, which is exactly the work in
question.

## Migration

`XYView`'s persistence is replaced by the shared trail, so two public names go:

| today | after |
|---|---|
| `XYView.persist` (QCheckBox) | `XYView.persistence.persist` |
| `XYView.GHOSTS = 24` | `PersistenceControls` depth, default 24 |
| `XYView._ghosts`, `_add_ghost`, `_drop_ghosts` | `PersistenceTrail` |

Three existing tests in `tests/test_gui_analysis_views.py` reference
`xy.persist` and `xy._ghosts` and are rewritten against the trail. The X/Y
figure in `docs/gui.rst` shows the old single `Persist` checkbox and is
re-shot with `spike/shoot_gui_figures.py`.

## Testing

**Without Qt** — pure functions, tested directly:

- the opacity curve: `0.5 * 0.5**(age/half_life)`, its endpoints, and that fade
  off is flat;
- nearest-sample search in pixel space, including that it picks the right curve
  when two channels overlap and the right point when the view is zoomed
  anisotropically;
- readout formatting: SI prefixes, negative values, `1/Δ` when Δ is zero
  (reported as `--`, not an exception).

**With Qt** (`-m gui`, offscreen):

- depth trims the trail to exactly that many frames, and a frame is all
  channels — 24 frames of a 2-channel capture is 48 curves, not 24;
- changing depth or half-life restyles without clearing; changing acquisition
  settings clears;
- the legend does not grow as the trail fills;
- the spectrum cursor readout reports hertz in both linear and log mode — the
  regression test for the C-18 trap;
- cursor controls driven with real mouse events, per the repo's existing note
  that actuated controls are tested that way.

**On hardware** (`-m "gui and hardware"`): a trail of 24 frames renders and the
frame budget is met at 30 Hz with both channels at 12 000 samples.

## Risks

- **Two busy control rows.** Three views each grow a second row of six-plus
  widgets. If it reads as cluttered at the bench the fallback is to collapse
  persistence behind a small popover, but that hides controls the user asked to
  have to hand, so it is not the starting point.
- **Cursor drag versus pyqtgraph's pan.** `InfiniteLine(movable=True)` claims
  the drag when the pointer is over it, so panning near a cursor becomes
  fiddly. Accepted; it is how every scope behaves.
- **Hover cost.** The snap searches every visible curve on every mouse move.
  At 12 000 points × 2 channels that is a 24 000-element argmin per event,
  roughly 20 µs with numpy — fine, but it must not be done per *ghost*. Only
  live curves are searched.

## Decision record

Entries to write when this lands:

- **D-0025** — persistence controls live per view, not in a shared panel, and
  the trail fades exponentially by half-life rather than linearly over the
  depth, so that depth and fade are independent.
- **D-0015** is implemented, not superseded: this is the line overlay it chose.
- `PLAN.md` M5 outcome, noting that cursors were added to the milestone and
  that the waterfall was deliberately excluded from both features.
