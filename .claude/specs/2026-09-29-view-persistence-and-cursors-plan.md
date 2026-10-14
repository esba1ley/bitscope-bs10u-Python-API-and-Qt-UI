# View persistence and cursors — implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Give the scope, spectrum and X/Y views a configurable persistence
trail and a cursor overlay — two draggable cursors per axis with deltas, plus a
hover readout that snaps to the nearest sample.

**Architecture:** Four new modules under `bitscope/gui/views/`. Two are pure —
no Qt, no pyqtgraph — and hold the fade curve and the readout maths. Two wrap
them in pyqtgraph items owned by a plot. Each of the three views composes a
`PersistenceTrail` and a `CursorOverlay` and puts the shared control widgets in
a second control row. Nothing goes into `ThrottledView`.

**Tech Stack:** Python 3.12 (3.11/3.13 also supported), PySide6, pyqtgraph,
numpy, pytest + pytest-qt, ruff, Sphinx.

**Spec:** `.claude/specs/2026-09-28-view-persistence-and-cursors-design.md`

## Global Constraints

- **Docstrings are numpydoc**, enforced by ruff pydocstyle (`convention = "numpy"`).
  Any docstring containing a backslash must be a raw string (`r"""`) or D301 fires.
  Tests are exempt from `D103`/`D102` only.
- **The Sphinx build runs with `-n -W` and must stay warning-free.**
  Run `make -C docs strict` before the commit of any task that touches a
  docstring or a `docs/` page. A broken cross-reference fails the build.
- **Importing `bitscope` must not import Qt.** Three tests enforce this. Nothing
  in `bitscope/gui/` may be imported from `bitscope/` proper.
- **Control crosses the GUI thread boundary by signal, never by
  `QMetaObject.invokeMethod`** (D-0016).
- **GUI tests run offscreen:** `QT_QPA_PLATFORM=offscreen pytest -q -m gui`.
  Hardware tests are marked `@pytest.mark.hardware`.
- **Run `ruff check . && ruff format --check .` before every commit.**
- **Commit message style:** `<type>(<scope>): <imperative description>`, types
  `fix|feat|refactor|docs|test|chore|perf|build|ci|style`. End every commit
  message with:
  `Co-Authored-By: Claude Opus 5 (1M context) <noreply@anthropic.com>`
- **Do not push.** The bench owner pushes; never run `git push`.
- **pyqtgraph log mode transforms the data, not the axis** (JOURNAL C-18). Any
  value handed to or read from a plot item on a log axis must be converted.
- **`Trace.seconds` is piecewise in shot modes** (JOURNAL C-30). Never assume a
  uniform sample interval; the hover search uses the actual `seconds` array.

---

### Task 1: The fade curve

**Files:**
- Create: `bitscope/gui/views/fade.py`
- Test: `tests/test_gui_fade.py`

**Interfaces:**
- Consumes: nothing.
- Produces: `ghost_opacity(age: int, *, fade: bool, half_life: float) -> float`,
  `FLAT_OPACITY = 0.25`, `NEWEST_OPACITY = 0.5`.

- [ ] **Step 1: Write the failing test**

Create `tests/test_gui_fade.py`:

```python
"""The opacity curve behind the persistence trail. Pure maths, no Qt."""

from __future__ import annotations

from itertools import pairwise

import pytest

from bitscope.gui.views.fade import FLAT_OPACITY, NEWEST_OPACITY, ghost_opacity


class TestGhostOpacity:
    """opacity = NEWEST * 0.5 ** (age / half_life), or flat when fade is off."""

    def test_fade_off_is_flat_at_every_age(self):
        for age in (0, 1, 7, 200):
            assert ghost_opacity(age, fade=False, half_life=8.0) == FLAT_OPACITY

    def test_the_newest_ghost_is_at_full_ghost_opacity(self):
        assert ghost_opacity(0, fade=True, half_life=8.0) == pytest.approx(NEWEST_OPACITY)

    def test_one_half_life_halves_it(self):
        assert ghost_opacity(8, fade=True, half_life=8.0) == pytest.approx(NEWEST_OPACITY / 2)

    def test_two_half_lives_quarter_it(self):
        assert ghost_opacity(16, fade=True, half_life=8.0) == pytest.approx(NEWEST_OPACITY / 4)

    def test_it_decays_monotonically(self):
        values = [ghost_opacity(age, fade=True, half_life=5.0) for age in range(40)]
        assert all(b < a for a, b in pairwise(values))

    def test_it_asymptotes_rather_than_reaching_zero(self):
        """Depth sets the cutoff, not the fade -- so nothing is ever exactly 0."""
        assert ghost_opacity(1000, fade=True, half_life=8.0) > 0.0

    def test_a_shorter_half_life_fades_faster(self):
        assert ghost_opacity(8, fade=True, half_life=2.0) < ghost_opacity(
            8, fade=True, half_life=16.0
        )

    @pytest.mark.parametrize("half_life", [0.0, -1.0])
    def test_a_nonpositive_half_life_is_refused(self, half_life):
        """It would divide by zero or make the trail brighten with age."""
        with pytest.raises(ValueError, match="half_life must be positive"):
            ghost_opacity(1, fade=True, half_life=half_life)

    def test_a_negative_age_is_refused(self):
        with pytest.raises(ValueError, match="age must not be negative"):
            ghost_opacity(-1, fade=True, half_life=8.0)
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `QT_QPA_PLATFORM=offscreen python3 -m pytest -q tests/test_gui_fade.py`
Expected: FAIL — `ModuleNotFoundError: No module named 'bitscope.gui.views.fade'`

- [ ] **Step 3: Write the implementation**

Create `bitscope/gui/views/fade.py`:

```python
"""How a persistence trail's brightness falls off with age.

Separated from the trail itself so the curve can be reasoned about and tested
without a plot, a widget or an event loop. Nothing here imports Qt.
"""

from __future__ import annotations

#: Opacity of every ghost when fade is switched off. Matches what ``XYView``
#: used before persistence became configurable, so turning fade off reproduces
#: the display this replaced.
FLAT_OPACITY = 0.25

#: Opacity of the most recent ghost when fade is on. Brighter than the flat
#: value because the trail now has somewhere to decay to.
NEWEST_OPACITY = 0.5


def ghost_opacity(age: int, *, fade: bool, half_life: float) -> float:
    r"""Return the opacity of a ghost *age* captures behind the live trace.

    With fade on the trail decays exponentially,
    :math:`\mathrm{opacity} = N \cdot 2^{-age/h}`, so that the depth and the
    fade rate stay independent of one another: a half-life says how fast a
    trace dims regardless of how many are kept, whereas a linear ramp to zero
    over the whole trail would re-scale everything on screen whenever the depth
    changed.

    The curve asymptotes rather than reaching zero. What removes a ghost is the
    depth, not the fade.

    Parameters
    ----------
    age : int
        Captures since this frame was the live one. The newest ghost is 0.
    fade : bool
        Whether to fade at all. When false every ghost sits at
        :data:`FLAT_OPACITY`.
    half_life : float
        Captures over which a ghost halves in brightness. Ignored when *fade*
        is false, but still validated, so that a bad value is reported when it
        is set rather than when it is first used.

    Returns
    -------
    float
        Opacity in 0..1.

    Raises
    ------
    ValueError
        If *half_life* is not positive, or *age* is negative.
    """
    if half_life <= 0:
        raise ValueError(f"half_life must be positive, got {half_life}")
    if age < 0:
        raise ValueError(f"age must not be negative, got {age}")
    if not fade:
        return FLAT_OPACITY
    return NEWEST_OPACITY * 0.5 ** (age / half_life)
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `QT_QPA_PLATFORM=offscreen python3 -m pytest -q tests/test_gui_fade.py`
Expected: PASS, 9 tests.

- [ ] **Step 5: Lint, then commit**

```bash
ruff check . && ruff format --check .
git add bitscope/gui/views/fade.py tests/test_gui_fade.py
git commit -m "feat(gui): add the persistence fade curve

Exponential by half-life rather than a linear ramp over the depth, so that
the depth and the fade rate are independent: a linear ramp re-scales the
brightness of every trace on screen whenever the depth changes.

Pure maths in its own module, with no Qt import, so the curve is tested
without a plot or an event loop.

Co-Authored-By: Claude Opus 5 (1M context) <noreply@anthropic.com>"
```

---

### Task 2: Readout formatting and the nearest-sample search

**Files:**
- Create: `bitscope/gui/views/readout.py`
- Test: `tests/test_gui_readout.py`

**Interfaces:**
- Consumes: nothing.
- Produces:
  - `format_si(value: float, unit: str, digits: int = 4) -> str`
  - `axis_readout(name: str, first: float, second: float, unit: str, *, reciprocal: bool = False, reciprocal_unit: str = "Hz") -> str`
  - `nearest_point(curves, x, y, x_per_pixel, y_per_pixel) -> tuple[str, float, float] | None`
    where `curves` is `Sequence[tuple[str, ndarray, ndarray]]` of
    `(label, xs, ys)`.

- [ ] **Step 1: Write the failing test**

Create `tests/test_gui_readout.py`:

```python
"""Cursor readout formatting and the hover snap. Pure maths, no Qt."""

from __future__ import annotations

import numpy as np
import pytest

from bitscope.gui.views.readout import axis_readout, format_si, nearest_point


class TestFormatSi:
    """Values carry a unit and an SI prefix, so an axis never reads (x0.001)."""

    @pytest.mark.parametrize(
        ("value", "expected"),
        [
            (0.00042, "420.0 µs"),
            (0.0021, "2.100 ms"),
            (1.5, "1.500 s"),
            (0.0, "0.000 s"),
            (-0.0021, "-2.100 ms"),
            (1.2e-9, "1.200 ns"),
        ],
    )
    def test_it_picks_the_prefix_from_the_magnitude(self, value, expected):
        assert format_si(value, "s") == expected

    def test_large_values_take_a_positive_prefix(self):
        assert format_si(2000.2, "Hz") == "2.000 kHz"
        assert format_si(3.0e6, "Hz") == "3.000 MHz"

    @pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf")])
    def test_a_value_that_is_not_a_number_reads_as_unknown(self, value):
        """Better a dash than "nan V" on screen, or a formatting exception."""
        assert format_si(value, "V") == "--"


class TestAxisReadout:
    """One line per enabled axis: both cursors, the delta, sometimes 1/delta."""

    def test_it_reports_both_cursors_and_the_delta(self):
        line = axis_readout("Y", 0.412, 3.298, "V")
        assert "0.412 V" in line and "3.298 V" in line
        assert "Δ 2.886 V" in line
        assert line.startswith("Y")

    def test_the_delta_is_unsigned(self):
        """Which cursor the user dragged first is not a measurement.

        Only the delta is order-free: the two positions are still reported in
        the order given, so the whole line differs.
        """
        forward = axis_readout("X", 0.2, 0.7, "s")
        backward = axis_readout("X", 0.7, 0.2, "s")
        assert "\u0394 500.0 ms" in forward
        assert "\u0394 500.0 ms" in backward

    def test_the_reciprocal_is_included_when_asked_for(self):
        line = axis_readout("X", 0.00021, 0.00071, "s", reciprocal=True)
        assert "1/Δ 2.000 kHz" in line

    def test_the_reciprocal_is_omitted_when_not_asked_for(self):
        assert "1/Δ" not in axis_readout("X", 0.00021, 0.00071, "s")

    def test_a_zero_delta_has_no_reciprocal(self):
        """1/0 is not a frequency, and must not raise on screen."""
        line = axis_readout("X", 0.5, 0.5, "s", reciprocal=True)
        assert "1/Δ --" in line


class TestNearestPoint:
    """The hover snap, computed in pixel space rather than data space."""

    def test_it_finds_the_nearest_sample(self):
        xs = np.array([0.0, 1.0, 2.0, 3.0])
        ys = np.array([0.0, 10.0, 20.0, 30.0])
        found = nearest_point([("CHA", xs, ys)], 1.9, 19.0, 1.0, 1.0)
        assert found == ("CHA", 2.0, 20.0)

    def test_it_picks_the_nearer_of_two_curves(self):
        xs = np.array([0.0, 1.0, 2.0])
        found = nearest_point(
            [("CHA", xs, np.array([0.0, 0.0, 0.0])),
             ("CHB", xs, np.array([5.0, 5.0, 5.0]))],
            1.0, 4.6, 1.0, 1.0,
        )
        assert found[0] == "CHB"

    def test_the_axes_are_weighted_by_their_own_scales(self):
        """A data-space distance is swamped by whichever axis carries bigger numbers.

        The two methods must actually disagree here or the test proves nothing.
        With x spanning 1 and y spanning a million, the unnormalised distances
        are 1.6e11 and 3.6e11 -- the first point wins, the x term contributing
        nothing. Normalised by each axis's own units-per-pixel they are 290 000
        and 90 000, and the second point wins. Verified by computation
        2026-09-29; see the ledger's pre-flight scan.
        """
        xs = np.array([0.0, 1.0])
        ys = np.array([0.0, 1_000_000.0])
        found = nearest_point([("CHA", xs, ys)], 1.0, 400_000.0, 0.002, 2000.0)
        assert found == ("CHA", 1.0, 1_000_000.0)

    def test_an_empty_curve_is_skipped(self):
        found = nearest_point(
            [("CHA", np.array([]), np.array([])),
             ("CHB", np.array([1.0]), np.array([2.0]))],
            0.0, 0.0, 1.0, 1.0,
        )
        assert found == ("CHB", 1.0, 2.0)

    def test_no_curves_at_all_returns_nothing(self):
        assert nearest_point([], 0.0, 0.0, 1.0, 1.0) is None

    def test_curves_that_are_all_empty_return_nothing(self):
        assert nearest_point([("CHA", np.array([]), np.array([]))], 0.0, 0.0, 1.0, 1.0) is None

    @pytest.mark.parametrize("scale", [0.0, -1.0])
    def test_a_nonpositive_scale_is_refused(self, scale):
        with pytest.raises(ValueError, match="must be positive"):
            nearest_point([("CHA", np.array([0.0]), np.array([0.0]))], 0.0, 0.0, scale, 1.0)
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `QT_QPA_PLATFORM=offscreen python3 -m pytest -q tests/test_gui_readout.py`
Expected: FAIL — `ModuleNotFoundError: No module named 'bitscope.gui.views.readout'`

- [ ] **Step 3: Write the implementation**

Create `bitscope/gui/views/readout.py`:

```python
"""Turning cursor positions and pointer positions into text.

Kept free of Qt so that the formatting and the nearest-sample search can be
tested directly. :class:`~bitscope.gui.views.cursors.CursorOverlay` supplies
the coordinates; everything about how they read is here.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

import numpy as np
from numpy.typing import NDArray

#: Shown in place of a value that is not a number, and in place of a
#: reciprocal whose delta is zero.
UNKNOWN = "--"

#: SI prefixes by power of a thousand, from pico to giga. Wide enough for
#: nanoseconds at one end and megahertz at the other, which bounds this
#: instrument comfortably.
_PREFIXES = ((-4, "p"), (-3, "n"), (-2, "µ"), (-1, "m"), (0, ""), (1, "k"), (2, "M"), (3, "G"))


def format_si(value: float, unit: str, digits: int = 4) -> str:
    """Format *value* with an SI prefix and *unit*.

    Parameters
    ----------
    value : float
        The quantity, in base SI units.
    unit : str
        Unit symbol, without a prefix --- ``"s"``, ``"V"``, ``"Hz"``.
    digits : int, optional
        Significant digits to show.

    Returns
    -------
    str
        For example ``"420.0 µs"``. :data:`UNKNOWN` if *value* is not
        finite.
    """
    if not math.isfinite(value):
        return UNKNOWN
    if value == 0.0:
        return f"{0.0:.{digits - 1}f} {unit}"

    power = math.floor(math.log10(abs(value)) / 3)
    lowest, highest = _PREFIXES[0][0], _PREFIXES[-1][0]
    power = max(lowest, min(highest, power))
    prefix = dict(_PREFIXES)[power]

    scaled = value / (1000.0**power)
    # Significant digits, not decimal places: 2.100 ms and 420.0 us should both
    # read to four figures rather than to a fixed number of decimals.
    decimals = max(0, digits - 1 - int(math.floor(math.log10(abs(scaled)))))
    return f"{scaled:.{decimals}f} {prefix}{unit}"


def axis_readout(
    name: str,
    first: float,
    second: float,
    unit: str,
    *,
    reciprocal: bool = False,
    reciprocal_unit: str = "Hz",
) -> str:
    """Build one axis's line of the cursor readout.

    Parameters
    ----------
    name : str
        Axis label, ``"X"`` or ``"Y"``.
    first, second : float
        The two cursor positions, in base SI units.
    unit : str
        Unit symbol for this axis.
    reciprocal : bool, optional
        Whether to append ``1/Δ``. Meaningful on a time axis, where the
        reciprocal of an interval is a frequency; meaningless on a frequency or
        a voltage axis.
    reciprocal_unit : str, optional
        Unit for that reciprocal.

    Returns
    -------
    str
    """
    delta = abs(second - first)
    parts = [
        name,
        format_si(first, unit),
        format_si(second, unit),
        f"Δ {format_si(delta, unit)}",
    ]
    if reciprocal:
        # A zero delta is an ordinary state -- the cursors start together and
        # the user drags them apart -- so it reads as unknown rather than
        # raising or showing an infinity.
        shown = format_si(1.0 / delta, reciprocal_unit) if delta else UNKNOWN
        parts.append(f"1/Δ {shown}")
    return "   ".join(parts)


def nearest_point(
    curves: Sequence[tuple[str, NDArray[np.floating], NDArray[np.floating]]],
    x: float,
    y: float,
    x_per_pixel: float,
    y_per_pixel: float,
) -> tuple[str, float, float] | None:
    """Find the sample nearest ``(x, y)`` across every curve.

    Distance is measured in **pixels**, not in data units. The two axes carry
    different quantities --- seconds against volts, hertz against decibels ---
    so a data-space distance is dominated by whichever axis happens to hold the
    larger numbers, and would snap to a point far from the pointer whenever the
    view is zoomed anisotropically.

    Parameters
    ----------
    curves : sequence of (str, ndarray, ndarray)
        ``(label, xs, ys)`` per curve. Empty curves are skipped.
    x, y : float
        Pointer position, in data coordinates.
    x_per_pixel, y_per_pixel : float
        Data units per pixel on each axis, used to normalise the distance.

    Returns
    -------
    tuple of (str, float, float) or None
        The label and coordinates of the nearest sample, or ``None`` if there
        are no samples at all.

    Raises
    ------
    ValueError
        If either scale is not positive.
    """
    if x_per_pixel <= 0 or y_per_pixel <= 0:
        raise ValueError(
            f"x_per_pixel and y_per_pixel must be positive, got {x_per_pixel}, {y_per_pixel}"
        )

    best: tuple[str, float, float] | None = None
    best_distance = math.inf
    for label, xs, ys in curves:
        if len(xs) == 0:
            continue
        dx = (np.asarray(xs, dtype=float) - x) / x_per_pixel
        dy = (np.asarray(ys, dtype=float) - y) / y_per_pixel
        squared = dx * dx + dy * dy
        index = int(np.argmin(squared))
        if squared[index] < best_distance:
            best_distance = float(squared[index])
            best = (label, float(xs[index]), float(ys[index]))
    return best
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `QT_QPA_PLATFORM=offscreen python3 -m pytest -q tests/test_gui_readout.py`
Expected: PASS, 20 tests.

- [ ] **Step 5: Lint, then commit**

```bash
ruff check . && ruff format --check .
git add bitscope/gui/views/readout.py tests/test_gui_readout.py
git commit -m "feat(gui): add cursor readout formatting and the hover snap

The nearest-sample search measures distance in pixels rather than data
units. The axes carry different quantities -- seconds against volts, hertz
against decibels -- so a data-space distance is dominated by whichever axis
holds the larger numbers and snaps to a point far from the pointer whenever
the view is zoomed anisotropically. A test drives that case directly.

1/delta reads as -- rather than raising when the cursors coincide, which is
the state they start in.

Co-Authored-By: Claude Opus 5 (1M context) <noreply@anthropic.com>"
```

---

### Task 3: `PersistenceTrail`

**Files:**
- Create: `bitscope/gui/views/persistence.py`
- Test: `tests/test_gui_persistence.py`

**Interfaces:**
- Consumes: `ghost_opacity`, `FLAT_OPACITY`, `NEWEST_OPACITY` from Task 1.
- Produces: `PersistenceTrail(plot)` with `configure(*, depth, fade, half_life)`,
  `push(items)` where `items` is `Sequence[tuple[ndarray, ndarray, str]]` of
  `(xs, ys, colour)`, `clear()`, and the read-only property `frames -> int`.
  `DEFAULT_DEPTH = 24`, `DEFAULT_HALF_LIFE = 8.0`, `MAXIMUM_DEPTH = 200`.

- [ ] **Step 1: Write the failing test**

Create `tests/test_gui_persistence.py`:

```python
"""The persistence trail: ghost frames behind a plot's live curves."""

from __future__ import annotations

from itertools import pairwise

import numpy as np
import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyqtgraph")

import pyqtgraph as pg  # noqa: E402

from bitscope.gui.views.fade import FLAT_OPACITY, NEWEST_OPACITY  # noqa: E402
from bitscope.gui.views.persistence import PersistenceTrail  # noqa: E402

pytestmark = pytest.mark.gui


def frame(offset=0.0, colour="#1f77b4"):
    """One frame of one curve."""
    xs = np.linspace(0.0, 1.0, 16)
    return [(xs, xs + offset, colour)]


@pytest.fixture
def plot(qtbot):
    """A plot widget registered with qtbot, so it is destroyed cleanly."""
    widget = pg.PlotWidget()
    qtbot.addWidget(widget)
    return widget


@pytest.fixture
def trail(plot):
    return PersistenceTrail(plot.getPlotItem())


class TestTrail:
    def test_it_starts_empty(self, trail):
        assert trail.frames == 0

    def test_pushing_adds_a_frame(self, trail):
        trail.push(frame())
        assert trail.frames == 1

    def test_it_is_trimmed_to_the_depth(self, trail):
        trail.configure(depth=3, fade=False, half_life=8.0)
        for index in range(10):
            trail.push(frame(offset=index))
        assert trail.frames == 3

    def test_a_frame_is_every_curve_in_it(self, trail):
        """Depth counts frames, not curves, so two channels still make one.

        Counting curves would make the same depth mean different things
        depending on how many channels are enabled, and would let a trim cut a
        two-channel frame in half.
        """
        trail.configure(depth=2, fade=False, half_life=8.0)
        xs = np.linspace(0.0, 1.0, 8)
        for _ in range(5):
            trail.push([(xs, xs, "#1f77b4"), (xs, xs + 1, "#ff9f1c")])
        assert trail.frames == 2
        assert len(trail._items) == 4, "two frames of two curves"

    def test_clearing_drops_everything(self, trail):
        for _ in range(4):
            trail.push(frame())
        trail.clear()
        assert trail.frames == 0

    def test_lowering_the_depth_trims_immediately(self, trail):
        """Not on the next push -- the user expects the screen to respond."""
        trail.configure(depth=10, fade=False, half_life=8.0)
        for index in range(10):
            trail.push(frame(offset=index))
        trail.configure(depth=3, fade=False, half_life=8.0)
        assert trail.frames == 3


class TestOpacity:
    def test_without_fade_every_ghost_is_flat(self, trail):
        trail.configure(depth=8, fade=False, half_life=8.0)
        for _ in range(5):
            trail.push(frame())
        assert {round(item.opacity(), 6) for item in trail._items} == {FLAT_OPACITY}

    def test_with_fade_the_newest_is_brightest(self, trail):
        trail.configure(depth=8, fade=True, half_life=4.0)
        for index in range(5):
            trail.push(frame(offset=index))
        opacities = [item.opacity() for item in trail._items]
        # _items holds oldest first, so brightness must increase along it.
        # pairwise, not zip(xs, xs[1:], strict=True): those differ in length by
        # one and strict=True raises. Also what ruff RUF007 wants.
        assert all(b > a for a, b in pairwise(opacities))
        assert opacities[-1] == pytest.approx(NEWEST_OPACITY)

    def test_changing_the_half_life_restyles_without_clearing(self, trail):
        trail.configure(depth=8, fade=True, half_life=16.0)
        for index in range(5):
            trail.push(frame(offset=index))
        before = [item.opacity() for item in trail._items]
        trail.configure(depth=8, fade=True, half_life=2.0)
        after = [item.opacity() for item in trail._items]
        assert trail.frames == 5, "restyling must not destroy the trail"
        assert after[0] < before[0], "the oldest ghost faded further"

    def test_turning_fade_off_returns_every_ghost_to_flat(self, trail):
        trail.configure(depth=8, fade=True, half_life=4.0)
        for index in range(5):
            trail.push(frame(offset=index))
        trail.configure(depth=8, fade=False, half_life=4.0)
        assert {round(item.opacity(), 6) for item in trail._items} == {FLAT_OPACITY}


class TestPlotIntegration:
    def test_ghosts_are_added_to_and_removed_from_the_plot(self, plot, trail):
        trail.configure(depth=2, fade=False, half_life=8.0)
        before = len(plot.getPlotItem().items)
        for index in range(6):
            trail.push(frame(offset=index))
        assert len(plot.getPlotItem().items) == before + 2
        trail.clear()
        assert len(plot.getPlotItem().items) == before

    def test_ghosts_do_not_join_the_legend(self, plot, trail):
        """A named item registers a legend entry -- 24 ghosts, 24 rows of CHA."""
        legend = plot.getPlotItem().addLegend()
        plot.getPlotItem().plot([0, 1], [0, 1], name="CHA")
        before = len(legend.items)
        trail.configure(depth=8, fade=False, half_life=8.0)
        for index in range(8):
            trail.push(frame(offset=index))
        assert len(legend.items) == before

    @pytest.mark.parametrize("depth", [0, -1, 201])
    def test_an_impossible_depth_is_refused(self, trail, depth):
        with pytest.raises(ValueError, match="depth must be"):
            trail.configure(depth=depth, fade=False, half_life=8.0)
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `QT_QPA_PLATFORM=offscreen python3 -m pytest -q tests/test_gui_persistence.py`
Expected: FAIL — `ModuleNotFoundError: No module named 'bitscope.gui.views.persistence'`

- [ ] **Step 3: Write the implementation**

Create `bitscope/gui/views/persistence.py`:

```python
"""The trail of past frames drawn behind a plot's live curves.

Persistence makes visible what a single trace cannot: jitter, drift, and a
glitch that fires once in fifty captures. D-0015 settled how it is drawn ---
overlaid lines at low opacity, not a density heatmap --- after the heatmap was
built and found to couple its fidelity to the zoom level.

The trail knows nothing about which view owns it. A *frame* is one capture's
worth of curves, however many that is, so a depth means the same thing whether
one channel is enabled or two.

Not to be confused with :class:`bitscope.analysis.PersistenceAccumulator`,
which is the density-histogram machinery D-0015 declined to render.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING

import pyqtgraph as pg

from bitscope.gui.views.fade import ghost_opacity

if TYPE_CHECKING:
    import numpy as np
    from numpy.typing import NDArray

#: Frames kept by default. What ``XYView`` used before persistence became
#: configurable.
DEFAULT_DEPTH = 24

#: Captures over which a ghost halves in brightness, by default.
DEFAULT_HALF_LIFE = 8.0

#: The deepest trail offered. Measured 2026-09-28: 128 frames of 12 000 points
#: on two channels costs 7.1 ms a frame against a 33 ms budget, so the ceiling
#: is set by memory rather than by frame time. See the design spec.
MAXIMUM_DEPTH = 200

#: One frame: a sequence of ``(xs, ys, colour)``.
Frame = Sequence[tuple["NDArray[np.floating]", "NDArray[np.floating]", str]]


class PersistenceTrail:
    """Ghost copies of recent frames, behind the live curves of one plot.

    Parameters
    ----------
    plot : pyqtgraph.PlotItem
        The plot to draw into.

    Attributes
    ----------
    frames : int
        How many frames are currently held.
    """

    def __init__(self, plot: pg.PlotItem):
        self._plot = plot
        self._frames: list[list[pg.PlotDataItem]] = []
        self._depth = DEFAULT_DEPTH
        self._fade = False
        self._half_life = DEFAULT_HALF_LIFE

    # -- configuration -----------------------------------------------------

    def configure(self, *, depth: int, fade: bool, half_life: float) -> None:
        """Set the trail's length and how fast it fades.

        Trims and restyles in place. Changing how a trail *looks* never
        destroys it --- only a change in what the data means does that, which
        is the owning view's decision, not this one's.

        Parameters
        ----------
        depth : int
            Frames to keep, 1 to :data:`MAXIMUM_DEPTH`.
        fade : bool
            Whether older frames dim.
        half_life : float
            Captures over which a frame halves in brightness.

        Raises
        ------
        ValueError
            If *depth* is outside 1..:data:`MAXIMUM_DEPTH`, or *half_life* is
            not positive.
        """
        if not 1 <= depth <= MAXIMUM_DEPTH:
            raise ValueError(f"depth must be 1..{MAXIMUM_DEPTH}, got {depth}")
        if half_life <= 0:
            raise ValueError(f"half_life must be positive, got {half_life}")
        self._depth, self._fade, self._half_life = depth, fade, half_life
        self._trim()
        self._restyle()

    # -- state -------------------------------------------------------------

    @property
    def frames(self) -> int:
        """How many frames are currently held."""
        return len(self._frames)

    @property
    def _items(self) -> list[pg.PlotDataItem]:
        """Every ghost curve, oldest frame first. For tests and restyling."""
        return [item for frame in self._frames for item in frame]

    # -- drawing -----------------------------------------------------------

    def push(self, items: Frame) -> None:
        """Demote one frame's curves to ghosts.

        Parameters
        ----------
        items : sequence of (ndarray, ndarray, str)
            ``(xs, ys, colour)`` for each curve in the frame.
        """
        ghosts = []
        for xs, ys, colour in items:
            # No ``name=``: a named item registers a legend entry, and a full
            # trail would then put one row per ghost in the legend.
            ghost = self._plot.plot(xs, ys, pen=pg.mkPen(colour, width=1))
            ghosts.append(ghost)
        self._frames.append(ghosts)
        self._trim()
        self._restyle()

    def clear(self) -> None:
        """Drop the whole trail."""
        for item in self._items:
            self._plot.removeItem(item)
        self._frames.clear()

    # -- internals ---------------------------------------------------------

    def _trim(self) -> None:
        while len(self._frames) > self._depth:
            for item in self._frames.pop(0):
                self._plot.removeItem(item)

    def _restyle(self) -> None:
        newest = len(self._frames) - 1
        for position, frame in enumerate(self._frames):
            opacity = ghost_opacity(
                newest - position, fade=self._fade, half_life=self._half_life
            )
            for item in frame:
                item.setOpacity(opacity)
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `QT_QPA_PLATFORM=offscreen python3 -m pytest -q tests/test_gui_persistence.py`
Expected: PASS, 15 tests.

- [ ] **Step 5: Lint, check the docs build, then commit**

```bash
ruff check . && ruff format --check . && make -C docs strict
git add bitscope/gui/views/persistence.py tests/test_gui_persistence.py
git commit -m "feat(gui): add PersistenceTrail

Implements the line overlay D-0015 chose over a density heatmap. The trail
stores frames rather than curves, so a depth means the same thing whether
one channel is enabled or two, and a trim can never cut a two-channel frame
in half.

Ghosts are created without a name: a named plot item registers a legend
entry, and a full trail would otherwise put 24 rows of CHA in the legend.
A test asserts the legend does not grow.

Co-Authored-By: Claude Opus 5 (1M context) <noreply@anthropic.com>"
```

---

### Task 4: `CursorOverlay`

**Files:**
- Create: `bitscope/gui/views/cursors.py`
- Test: `tests/test_gui_cursors.py`

**Interfaces:**
- Consumes: `axis_readout`, `format_si`, `nearest_point` from Task 2. Do **not**
  import `UNKNOWN` — nothing here uses it, and an unused import fails ruff F401.
- Produces: `CursorOverlay(plot, *, x_unit, y_unit, reciprocal=False, parent=None)`
  — a `QObject` with signal `readoutChanged(str)`; methods
  `set_enabled(*, x=None, y=None)`, `set_curves(curves)`,
  `set_transform(to_plot, from_plot)`,
  `set_positions(*, x=None, y=None)` taking **data** units,
  `positions()` returning `dict[str, tuple[float, float]]` keyed `"x"` / `"y"`
  in **data** units, `readout() -> str`, and `hover_text(x, y) -> str` taking
  **plot** coordinates. Tasks 6–8 call `set_positions` and `set_enabled`.

- [ ] **Step 1: Write the failing test**

Create `tests/test_gui_cursors.py`:

```python
"""Two draggable cursors per axis, their deltas, and the hover snap."""

from __future__ import annotations

import numpy as np
import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyqtgraph")

import pyqtgraph as pg  # noqa: E402

from bitscope.gui.views.cursors import CursorOverlay  # noqa: E402

pytestmark = pytest.mark.gui


@pytest.fixture
def plot(qtbot):
    widget = pg.PlotWidget()
    qtbot.addWidget(widget)
    widget.setXRange(0.0, 1.0, padding=0)
    widget.setYRange(0.0, 10.0, padding=0)
    return widget


@pytest.fixture
def overlay(plot):
    return CursorOverlay(plot.getPlotItem(), x_unit="s", y_unit="V")


class TestEnabling:
    def test_cursors_start_hidden(self, overlay):
        assert not any(line.isVisible() for line in overlay._lines.values())

    def test_enabling_x_shows_only_the_vertical_pair(self, overlay):
        overlay.set_enabled(x=True)
        assert overlay._lines["x1"].isVisible() and overlay._lines["x2"].isVisible()
        assert not overlay._lines["y1"].isVisible()

    def test_each_axis_toggles_independently(self, overlay):
        overlay.set_enabled(x=True, y=True)
        overlay.set_enabled(x=False)
        assert not overlay._lines["x1"].isVisible()
        assert overlay._lines["y1"].isVisible(), "y must be unaffected"

    def test_the_pair_lands_apart_and_on_screen(self, overlay):
        """Two cursors on top of each other look like one and measure nothing."""
        overlay.set_enabled(x=True)
        first, second = overlay.positions()["x"]
        assert first != second
        assert 0.0 <= first <= 1.0 and 0.0 <= second <= 1.0


class TestReadout:
    def test_it_reports_both_cursors_and_the_delta(self, overlay):
        overlay.set_enabled(x=True)
        overlay.set_positions(x=(0.25, 0.75))
        assert "250.0 ms" in overlay.readout()
        assert "750.0 ms" in overlay.readout()
        assert "Δ 500.0 ms" in overlay.readout()

    def test_a_disabled_axis_is_absent_from_the_readout(self, overlay):
        overlay.set_enabled(x=True, y=False)
        assert not overlay.readout().startswith("Y")
        assert "V" not in overlay.readout()

    def test_moving_a_cursor_emits_the_new_readout(self, overlay, qtbot):
        overlay.set_enabled(x=True)
        with qtbot.waitSignal(overlay.readoutChanged, timeout=1000):
            overlay.set_positions(x=(0.1, 0.4))

    def test_the_reciprocal_appears_only_when_asked_for(self, plot):
        without = CursorOverlay(plot.getPlotItem(), x_unit="s", y_unit="V")
        without.set_enabled(x=True)
        without.set_positions(x=(0.2, 0.7))
        assert "1/Δ" not in without.readout()

        with_it = CursorOverlay(plot.getPlotItem(), x_unit="s", y_unit="V", reciprocal=True)
        with_it.set_enabled(x=True)
        with_it.set_positions(x=(0.2, 0.7))
        assert "1/Δ 2.000 Hz" in with_it.readout()


class TestLogTransform:
    """pyqtgraph log mode transforms the DATA, so positions need converting.

    JOURNAL C-18. Without this a cursor over a 3 kHz peak reports 3.5 Hz.
    """

    def test_positions_are_reported_in_data_units_under_a_transform(self, plot):
        overlay = CursorOverlay(plot.getPlotItem(), x_unit="Hz", y_unit="dB")
        overlay.set_transform(
            to_plot=lambda hz: float(np.log10(hz)),
            from_plot=lambda decades: float(10.0**decades),
        )
        overlay.set_enabled(x=True)
        overlay.set_positions(x=(1000.0, 3000.0))

        # Stored on the line in plot coordinates ...
        assert overlay._lines["x1"].value() == pytest.approx(3.0)
        # ... and reported back in hertz.
        first, second = overlay.positions()["x"]
        assert first == pytest.approx(1000.0)
        assert second == pytest.approx(3000.0)
        assert "3.000 kHz" in overlay.readout()

    def test_without_a_transform_positions_pass_straight_through(self, overlay):
        overlay.set_enabled(x=True)
        overlay.set_positions(x=(0.25, 0.75))
        assert overlay._lines["x1"].value() == pytest.approx(0.25)


class TestHover:
    def test_it_reports_the_nearest_sample(self, overlay):
        xs = np.linspace(0.0, 1.0, 11)
        overlay.set_curves([("CHA", xs, xs * 10.0)])
        assert overlay.hover_text(0.52, 5.1) == "CHA   500.0 ms   5.000 V"

    def test_with_no_curves_there_is_nothing_to_report(self, overlay):
        overlay.set_curves([])
        assert overlay.hover_text(0.5, 5.0) == ""

    def test_the_hover_reports_hertz_under_a_log_transform(self, plot):
        """The pointer arrives in plot coordinates and must be converted back."""
        overlay = CursorOverlay(plot.getPlotItem(), x_unit="Hz", y_unit="dB")
        overlay.set_transform(
            to_plot=lambda hz: float(np.log10(hz)),
            from_plot=lambda decades: float(10.0**decades),
        )
        frequencies = np.array([100.0, 1000.0, 10000.0])
        overlay.set_curves([("CHA", frequencies, np.array([-10.0, 0.0, -20.0]))])
        # Pointer at log10 = 3.01, i.e. just above 1 kHz.
        assert "1.000 kHz" in overlay.hover_text(3.01, -0.5)
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `QT_QPA_PLATFORM=offscreen python3 -m pytest -q tests/test_gui_cursors.py`
Expected: FAIL — `ModuleNotFoundError: No module named 'bitscope.gui.views.cursors'`

- [ ] **Step 3: Write the implementation**

Create `bitscope/gui/views/cursors.py`:

```python
"""Draggable measurement cursors and a hover readout, over one plot.

Two cursors per axis, each pair independently shown. They are **continuous and
never snap to samples**: they are the operator's instrument and go exactly
where they are put. Snapping would quantise a measurement to the sample grid,
and would make a delta depend on the sample rate rather than on the two chosen
positions --- the same gap between the same two features reading differently at
2 MSa/s and at 200 kSa/s.

The hover readout follows the opposite rule and *does* land on a real sample,
because it inspects the data rather than measuring the plane.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import TYPE_CHECKING

import pyqtgraph as pg
from PySide6.QtCore import QObject, Qt, Signal

from bitscope.gui.views.readout import axis_readout, format_si, nearest_point

if TYPE_CHECKING:
    import numpy as np
    from numpy.typing import NDArray

#: Pen for the cursors. Deliberately not a channel colour: a cursor belongs to
#: the plot, not to a trace, and colouring it like one would imply that it did.
CURSOR_COLOUR = "#8a8a8a"

#: Where a pair lands when first shown, as fractions of the visible range.
#: Apart, so that both are visible and the delta is not zero.
INITIAL_FRACTIONS = (1.0 / 3.0, 2.0 / 3.0)


def _identity(value: float) -> float:
    return value


class CursorOverlay(QObject):
    """Two draggable cursors per axis, with deltas and a hover readout.

    Parameters
    ----------
    plot : pyqtgraph.PlotItem
        The plot to draw into.
    x_unit, y_unit : str
        Unit symbols for the two axes, without a prefix.
    reciprocal : bool, optional
        Whether the X readout carries ``1/Δ``. True only where the X axis
        is time, and the reciprocal of an interval is therefore a frequency.
    parent : QObject, optional

    Attributes
    ----------
    readoutChanged : Signal
        Emitted with the new readout text whenever a cursor moves or a pair is
        shown or hidden.
    """

    readoutChanged = Signal(str)

    def __init__(
        self,
        plot: pg.PlotItem,
        *,
        x_unit: str,
        y_unit: str,
        reciprocal: bool = False,
        parent: QObject | None = None,
    ):
        super().__init__(parent)
        self._plot = plot
        self._units = {"x": x_unit, "y": y_unit}
        self._reciprocal = reciprocal
        self._curves: list[tuple[str, NDArray[np.floating], NDArray[np.floating]]] = []
        self._to_plot: Callable[[float], float] = _identity
        self._from_plot: Callable[[float], float] = _identity
        self._enabled = {"x": False, "y": False}

        pen = pg.mkPen(CURSOR_COLOUR, width=1, style=Qt.PenStyle.DashLine)
        hover = pg.mkPen(CURSOR_COLOUR, width=2, style=Qt.PenStyle.DashLine)
        self._lines: dict[str, pg.InfiniteLine] = {}
        for key, angle in (("x1", 90), ("x2", 90), ("y1", 0), ("y2", 0)):
            line = pg.InfiniteLine(angle=angle, movable=True, pen=pen, hoverPen=hover)
            line.setVisible(False)
            line.sigPositionChanged.connect(self._emit_readout)
            plot.addItem(line, ignoreBounds=True)
            self._lines[key] = line

    # -- configuration -----------------------------------------------------

    def set_transform(
        self, to_plot: Callable[[float], float], from_plot: Callable[[float], float]
    ) -> None:
        """Convert between data units and the plot's own coordinates.

        pyqtgraph's log mode transforms the *data*, so on a logarithmic
        frequency axis a line placed at 3000 lands at 3000 decades, far off
        screen, and a line read back over a 3 kHz peak reports 3.477
        (JOURNAL C-18). Both directions are needed: one to place a cursor, one
        to report where it is.

        Parameters
        ----------
        to_plot : callable
            Data units to plot coordinates.
        from_plot : callable
            Plot coordinates back to data units.
        """
        self._to_plot, self._from_plot = to_plot, from_plot

    def set_enabled(self, *, x: bool | None = None, y: bool | None = None) -> None:
        """Show or hide each axis's pair. ``None`` leaves that axis alone."""
        for axis, wanted in (("x", x), ("y", y)):
            if wanted is None or wanted == self._enabled[axis]:
                continue
            self._enabled[axis] = wanted
            if wanted:
                self._place_initially(axis)
            for key in (f"{axis}1", f"{axis}2"):
                self._lines[key].setVisible(wanted)
        self._emit_readout()

    def set_curves(
        self, curves: Sequence[tuple[str, NDArray[np.floating], NDArray[np.floating]]]
    ) -> None:
        """Tell the overlay what is on screen, for the hover snap.

        Live curves only --- never ghosts. The search is an argmin over every
        point of every curve given, so including a full persistence trail would
        multiply its cost by the depth for no gain.

        Parameters
        ----------
        curves : sequence of (str, ndarray, ndarray)
            ``(label, xs, ys)`` in **data** units.
        """
        self._curves = list(curves)

    # -- state -------------------------------------------------------------

    def positions(self) -> dict[str, tuple[float, float]]:
        """Both cursors of each enabled axis, in data units."""
        found = {}
        for axis in ("x", "y"):
            if not self._enabled[axis]:
                continue
            first = self._lines[f"{axis}1"].value()
            second = self._lines[f"{axis}2"].value()
            if axis == "x":
                first, second = self._from_plot(first), self._from_plot(second)
            found[axis] = (float(first), float(second))
        return found

    def set_positions(
        self, *, x: tuple[float, float] | None = None, y: tuple[float, float] | None = None
    ) -> None:
        """Place a pair, in data units."""
        for axis, wanted in (("x", x), ("y", y)):
            if wanted is None:
                continue
            first, second = wanted
            if axis == "x":
                first, second = self._to_plot(first), self._to_plot(second)
            self._lines[f"{axis}1"].setPos(first)
            self._lines[f"{axis}2"].setPos(second)
        self._emit_readout()

    def readout(self) -> str:
        """The current readout: one line per enabled axis."""
        lines = []
        for axis, label in (("x", "X"), ("y", "Y")):
            if axis not in self.positions():
                continue
            first, second = self.positions()[axis]
            lines.append(
                axis_readout(
                    label,
                    first,
                    second,
                    self._units[axis],
                    reciprocal=self._reciprocal and axis == "x",
                )
            )
        return "    ".join(lines)

    def hover_text(self, x: float, y: float) -> str:
        """Describe the sample nearest ``(x, y)``, given in plot coordinates."""
        view = self._plot.getViewBox()
        (left, right), (bottom, top) = view.viewRange()
        width, height = view.width() or 1, view.height() or 1
        found = nearest_point(
            self._curves,
            self._from_plot(x),
            y,
            abs(right - left) / width,
            abs(top - bottom) / height,
        )
        if found is None:
            return ""
        label, sample_x, sample_y = found
        return (
            f"{label}   {format_si(sample_x, self._units['x'])}"
            f"   {format_si(sample_y, self._units['y'])}"
        )

    # -- internals ---------------------------------------------------------

    def _place_initially(self, axis: str) -> None:
        view = self._plot.getViewBox()
        low, high = view.viewRange()[0 if axis == "x" else 1]
        span = high - low
        for key, fraction in zip(
            (f"{axis}1", f"{axis}2"), INITIAL_FRACTIONS, strict=True
        ):
            self._lines[key].setPos(low + span * fraction)

    def _emit_readout(self) -> None:
        self.readoutChanged.emit(self.readout())
```

Note the hover search normalises by the view's own span and pixel size, so the
`x_per_pixel` / `y_per_pixel` arguments from Task 2 are supplied from the live
viewport rather than assumed.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `QT_QPA_PLATFORM=offscreen python3 -m pytest -q tests/test_gui_cursors.py`
Expected: PASS, 13 tests.

- [ ] **Step 5: Lint, check the docs build, then commit**

```bash
ruff check . && ruff format --check . && make -C docs strict
git add bitscope/gui/views/cursors.py tests/test_gui_cursors.py
git commit -m "feat(gui): add CursorOverlay

Two draggable cursors per axis with deltas, and a hover readout that snaps
to the nearest sample. The cursors themselves never snap: they are the
operator's instrument and go exactly where they are put, and snapping would
make a delta depend on the sample rate rather than on the two chosen
positions.

set_transform carries the C-18 log-mode conversion in both directions.
pyqtgraph transforms the data rather than the axis, so without it a cursor
over a 3 kHz peak reports 3.5 Hz; a test asserts hertz in both modes.

Co-Authored-By: Claude Opus 5 (1M context) <noreply@anthropic.com>"
```

---

### Task 5: The two control widgets

**Files:**
- Modify: `bitscope/gui/views/controls.py` (append; update `__all__` at line 8)
- Test: `tests/test_gui_view_controls.py`

**Interfaces:**
- Consumes: `DEFAULT_DEPTH`, `DEFAULT_HALF_LIFE`, `MAXIMUM_DEPTH` from Task 3.
- Produces:
  - `PersistenceControls` — widgets `persist`, `depth`, `fade`, `half_life`;
    signal `changed`; properties `enabled -> bool`, `depth_frames -> int`,
    `fade_enabled -> bool`, `half_life_captures -> float`.
  - `CursorControls` — widgets `x_cursors`, `y_cursors`, `readout`;
    signal `changed`; properties `x_enabled -> bool`, `y_enabled -> bool`;
    method `show_readout(text: str)`.

- [ ] **Step 1: Write the failing test**

Create `tests/test_gui_view_controls.py`:

```python
"""The persistence and cursor control widgets shared by the curve views."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")
# controls.py imports persistence.py for its defaults, which imports pyqtgraph.
pytest.importorskip("pyqtgraph")

from bitscope.gui.views.controls import CursorControls, PersistenceControls  # noqa: E402
from bitscope.gui.views.persistence import DEFAULT_DEPTH, DEFAULT_HALF_LIFE  # noqa: E402

pytestmark = pytest.mark.gui


@pytest.fixture
def persistence(qtbot):
    widget = PersistenceControls()
    qtbot.addWidget(widget)
    return widget


@pytest.fixture
def cursors(qtbot):
    widget = CursorControls()
    qtbot.addWidget(widget)
    return widget


class TestPersistenceControls:
    def test_it_starts_off_at_the_documented_defaults(self, persistence):
        assert persistence.enabled is False
        assert persistence.depth_frames == DEFAULT_DEPTH
        assert persistence.half_life_captures == DEFAULT_HALF_LIFE

    def test_depth_is_dead_while_persistence_is_off(self, persistence):
        """A live control that does nothing is worse than a greyed-out one."""
        assert not persistence.depth.isEnabled()
        persistence.persist.setChecked(True)
        assert persistence.depth.isEnabled()

    def test_the_half_life_is_dead_until_fade_is_on(self, persistence):
        persistence.persist.setChecked(True)
        assert not persistence.half_life.isEnabled()
        persistence.fade.setChecked(True)
        assert persistence.half_life.isEnabled()

    def test_the_half_life_goes_dead_again_when_persistence_goes_off(self, persistence):
        persistence.persist.setChecked(True)
        persistence.fade.setChecked(True)
        persistence.persist.setChecked(False)
        assert not persistence.half_life.isEnabled()

    @pytest.mark.parametrize("widget_name", ["persist", "fade"])
    def test_toggling_reports_a_change(self, persistence, qtbot, widget_name):
        with qtbot.waitSignal(persistence.changed, timeout=1000):
            getattr(persistence, widget_name).setChecked(True)

    def test_changing_the_depth_reports_a_change(self, persistence, qtbot):
        persistence.persist.setChecked(True)
        with qtbot.waitSignal(persistence.changed, timeout=1000):
            persistence.depth.setValue(64)
        assert persistence.depth_frames == 64

    def test_the_depth_cannot_be_set_past_what_the_trail_accepts(self, persistence):
        from bitscope.gui.views.persistence import MAXIMUM_DEPTH

        persistence.depth.setValue(10_000)
        assert persistence.depth_frames == MAXIMUM_DEPTH


class TestCursorControls:
    def test_both_axes_start_off(self, cursors):
        assert cursors.x_enabled is False
        assert cursors.y_enabled is False

    def test_each_axis_toggles_independently(self, cursors):
        cursors.x_cursors.setChecked(True)
        assert cursors.x_enabled is True
        assert cursors.y_enabled is False

    def test_toggling_reports_a_change(self, cursors, qtbot):
        with qtbot.waitSignal(cursors.changed, timeout=1000):
            cursors.y_cursors.setChecked(True)

    def test_the_readout_is_displayed(self, cursors):
        cursors.show_readout("X  1.000 ms   2.000 ms")
        assert cursors.readout.text() == "X  1.000 ms   2.000 ms"

    def test_an_empty_readout_leaves_no_stray_text(self, cursors):
        cursors.show_readout("X  1.000 ms")
        cursors.show_readout("")
        assert cursors.readout.text() == ""
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `QT_QPA_PLATFORM=offscreen python3 -m pytest -q tests/test_gui_view_controls.py`
Expected: FAIL — `ImportError: cannot import name 'CursorControls'`

- [ ] **Step 3: Write the implementation**

In `bitscope/gui/views/controls.py`, replace the `__all__` line (line 8) with:

```python
__all__ = [
    "MAXIMUM_HZ",
    "MINIMUM_HZ",
    "CursorControls",
    "FrequencyRange",
    "PersistenceControls",
]
```

Extend the imports at the top of the file:

```python
from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QCheckBox,
    QDoubleSpinBox,
    QHBoxLayout,
    QLabel,
    QSpinBox,
    QWidget,
)

from bitscope.gui.views.persistence import DEFAULT_DEPTH, DEFAULT_HALF_LIFE, MAXIMUM_DEPTH
```

Append to the end of the file:

```python
class PersistenceControls(QWidget):
    """Enable persistence, and say how deep and how fast it fades.

    A control that cannot do anything is disabled rather than left live: the
    depth and the fade are meaningless with persistence off, and the half-life
    is meaningless with fade off.

    Parameters
    ----------
    parent : QWidget, optional

    Attributes
    ----------
    changed : Signal
        Emitted whenever any of the four controls moves.
    """

    changed = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)

        self.persist = QCheckBox("Persist")
        self.persist.setToolTip(
            "Overlay recent frames behind the live trace, so jitter, drift and "
            "an occasional glitch become visible"
        )

        self.depth = QSpinBox()
        self.depth.setRange(1, MAXIMUM_DEPTH)
        self.depth.setValue(DEFAULT_DEPTH)
        self.depth.setSuffix(" deep")
        self.depth.setToolTip("How many past frames to keep")

        self.fade = QCheckBox("Fade")
        self.fade.setToolTip("Dim older frames, so the newest stands out from the trail")

        self.half_life = QDoubleSpinBox()
        self.half_life.setRange(1.0, 100.0)
        self.half_life.setDecimals(1)
        self.half_life.setValue(DEFAULT_HALF_LIFE)
        self.half_life.setSuffix(" cap")
        self.half_life.setToolTip("Captures over which a frame halves in brightness")

        for widget in (self.persist, self.fade):
            widget.toggled.connect(self._on_changed)
        for box in (self.depth, self.half_life):
            box.valueChanged.connect(self._on_changed)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        for widget in (self.persist, self.depth, self.fade, self.half_life):
            layout.addWidget(widget)

        self._apply_sensitivity()

    # -- state -------------------------------------------------------------

    @property
    def enabled(self) -> bool:
        """Whether persistence is switched on."""
        return self.persist.isChecked()

    @property
    def depth_frames(self) -> int:
        """Frames of history to keep."""
        return self.depth.value()

    @property
    def fade_enabled(self) -> bool:
        """Whether older frames dim."""
        return self.fade.isChecked()

    @property
    def half_life_captures(self) -> float:
        """Captures over which a frame halves in brightness."""
        return self.half_life.value()

    # -- internals ---------------------------------------------------------

    def _apply_sensitivity(self) -> None:
        self.depth.setEnabled(self.enabled)
        self.fade.setEnabled(self.enabled)
        self.half_life.setEnabled(self.enabled and self.fade_enabled)

    def _on_changed(self) -> None:
        self._apply_sensitivity()
        self.changed.emit()


class CursorControls(QWidget):
    """Show or hide each axis's cursor pair, and display the readout.

    Parameters
    ----------
    parent : QWidget, optional

    Attributes
    ----------
    changed : Signal
        Emitted when either pair is shown or hidden.
    """

    changed = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)

        self.x_cursors = QCheckBox("X")
        self.x_cursors.setToolTip("Two draggable vertical cursors, with their separation")
        self.y_cursors = QCheckBox("Y")
        self.y_cursors.setToolTip("Two draggable horizontal cursors, with their separation")
        for box in (self.x_cursors, self.y_cursors):
            box.toggled.connect(self.changed)

        #: Carries both the cursor readout and the hover readout.
        self.readout = QLabel("")

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(QLabel("Cursors"))
        layout.addWidget(self.x_cursors)
        layout.addWidget(self.y_cursors)
        layout.addWidget(self.readout, 1)

    # -- state -------------------------------------------------------------

    @property
    def x_enabled(self) -> bool:
        """Whether the vertical pair is shown."""
        return self.x_cursors.isChecked()

    @property
    def y_enabled(self) -> bool:
        """Whether the horizontal pair is shown."""
        return self.y_cursors.isChecked()

    def show_readout(self, text: str) -> None:
        """Display *text*, or clear the readout if it is empty."""
        self.readout.setText(text)
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `QT_QPA_PLATFORM=offscreen python3 -m pytest -q tests/test_gui_view_controls.py`
Expected: PASS, 13 tests.

- [ ] **Step 5: Lint, check the docs build, then commit**

```bash
ruff check . && ruff format --check . && make -C docs strict
git add bitscope/gui/views/controls.py tests/test_gui_view_controls.py
git commit -m "feat(gui): add the persistence and cursor control widgets

Shared by the three curve views. A control that cannot do anything is
disabled rather than left live: depth and fade mean nothing with
persistence off, and the half-life means nothing with fade off.

Co-Authored-By: Claude Opus 5 (1M context) <noreply@anthropic.com>"
```

---

### Task 6: Wire `XYView` onto the shared trail and cursors

This is the migration task. `XYView` already has persistence; it is replaced,
which removes `XYView.persist` and `XYView.GHOSTS` as public names.

**Files:**
- Modify: `bitscope/gui/views/xy.py` (lines 48–86 for construction; 110–118 for
  `draw`; 145–166 for the `_add_ghost` / `_drop_ghosts` / `_on_persist_toggled`
  internals, all of which go)
- Modify: `tests/test_gui_analysis_views.py` (the three tests at lines 508–529
  referencing `xy.persist` and `xy._ghosts`)

**Interfaces:**
- Consumes: `PersistenceTrail` (Task 3), `CursorOverlay` (Task 4),
  `PersistenceControls` / `CursorControls` (Task 5).
- Produces: `XYView.persistence` (a `PersistenceControls`), `XYView.cursors`
  (a `CursorControls`), `XYView.trail` (a `PersistenceTrail`),
  `XYView.overlay` (a `CursorOverlay`). The same four names are used by
  Tasks 7 and 8.

- [ ] **Step 1: Write the failing test**

In `tests/test_gui_analysis_views.py`, inside `class TestXY` (line 455),
**replace** the three existing tests that reference `xy.persist` and
`xy._ghosts` — `test_persistence_keeps_previous_figures`,
`test_the_trail_is_bounded`, and `test_turning_persistence_off_drops_the_trail`,
at roughly lines 508–529. Find them with:

```bash
grep -n "xy.persist\|xy._ghosts\|XYView.GHOSTS" tests/test_gui_analysis_views.py
```

The `xy` fixture is at line 46 and the `tone` helper at line 52. Replace those
three tests with:

```python
    def test_persistence_demotes_each_figure(self, xy, qtbot):
        xy.persistence.persist.setChecked(True)
        for _ in range(4):
            with qtbot.waitSignal(xy.framePainted, timeout=2000):
                xy.show_traces(tone(channels=("A", "B")))
        assert xy.trail.frames == 3, "each new figure demotes the last"

    def test_the_trail_is_bounded_by_the_depth(self, xy, qtbot):
        xy.persistence.persist.setChecked(True)
        xy.persistence.depth.setValue(5)
        for _ in range(15):
            with qtbot.waitSignal(xy.framePainted, timeout=2000):
                xy.show_traces(tone(channels=("A", "B")))
        assert xy.trail.frames == 5

    def test_turning_persistence_off_drops_the_trail(self, xy, qtbot):
        xy.persistence.persist.setChecked(True)
        for _ in range(3):
            with qtbot.waitSignal(xy.framePainted, timeout=2000):
                xy.show_traces(tone(channels=("A", "B")))
        xy.persistence.persist.setChecked(False)
        assert xy.trail.frames == 0

    def test_nothing_is_kept_while_persistence_is_off(self, xy, qtbot):
        for _ in range(4):
            with qtbot.waitSignal(xy.framePainted, timeout=2000):
                xy.show_traces(tone(channels=("A", "B")))
        assert xy.trail.frames == 0

    def test_the_cursor_readout_is_in_volts_on_both_axes(self, xy, qtbot):
        with qtbot.waitSignal(xy.framePainted, timeout=2000):
            xy.show_traces(tone(channels=("A", "B")))
        xy.cursors.x_cursors.setChecked(True)
        assert " V" in xy.cursors.readout.text()

    def test_the_xy_readout_has_no_reciprocal(self, xy, qtbot):
        """1/delta on a voltage axis is not a frequency and is meaningless."""
        with qtbot.waitSignal(xy.framePainted, timeout=2000):
            xy.show_traces(tone(channels=("A", "B")))
        xy.cursors.x_cursors.setChecked(True)
        assert "1/Δ" not in xy.cursors.readout.text()
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `QT_QPA_PLATFORM=offscreen python3 -m pytest -q tests/test_gui_analysis_views.py -k XY`
Expected: FAIL — `AttributeError: 'XYView' object has no attribute 'persistence'`

- [ ] **Step 3: Rewrite `XYView`**

In `bitscope/gui/views/xy.py`:

1. Extend the imports:

```python
from bitscope.gui.views.controls import CursorControls, PersistenceControls
from bitscope.gui.views.cursors import CursorOverlay
from bitscope.gui.views.persistence import PersistenceTrail
```

2. **Delete** the `self.persist` checkbox and its tooltip and `toggled`
   connection, **and the `controls.addWidget(self.persist)` line that puts it in
   the first row** — deleting the widget while leaving that line raises
   `NameError` at construction. Then delete the `GHOSTS` class attribute,
   `_ghosts`, `_add_ghost`, `_drop_ghosts` and `_on_persist_toggled` entirely.

3. In `__init__`, after the plot is created, add:

```python
        self.persistence = PersistenceControls()
        self.persistence.changed.connect(self._apply_persistence)
        self.cursors = CursorControls()
        self.cursors.changed.connect(self._apply_cursors)

        self.trail = PersistenceTrail(self.plot.getPlotItem())
        self.overlay = CursorOverlay(
            self.plot.getPlotItem(), x_unit="V", y_unit="V"
        )
        self.overlay.readoutChanged.connect(self.cursors.show_readout)
```

4. Build the second control row and add both rows to the layout, replacing the
   single `bar`:

```python
        second = QHBoxLayout()
        second.addWidget(self.persistence)
        second.addWidget(self.cursors, 1)
        second_bar = QWidget()
        second_bar.setLayout(second)

        self._layout.addWidget(bar)
        self._layout.addWidget(second_bar)
        self._layout.addWidget(self.plot, 1)
```

5. Replace the persistence branch in `draw` — the two lines reading
   `if self.persist.isChecked(): self._add_ghost()` — with a demotion of the
   *previous* figure before the new data is set:

```python
        if self.persistence.enabled:
            previous_x, previous_y = self._curve.getData()
            if previous_x is not None and len(previous_x):
                self.trail.push([(previous_x, previous_y, FIGURE_COLOUR)])

        self._curve.setData(np.asarray(b.volts[:width]), np.asarray(a.volts[:width]))
        self.overlay.set_curves(
            [("A against B", np.asarray(b.volts[:width]), np.asarray(a.volts[:width]))]
        )
```

   **Leave the `self._set_axis_provenance(a.volts_are_absolute, b.volts_are_absolute)`
   call at the end of `draw` exactly where it is.** It was added separately, is
   covered by its own tests, and this edit replaces only the two persistence lines
   and the `setData` call above it.

6. Update `clear` to drop the trail:

```python
    def clear(self) -> None:
        """Blank the figure and drop any persistence trail."""
        super().clear()
        self._curve.setData([], [])
        self.trail.clear()
        self.status.setText("")
```

   and replace the other `self._drop_ghosts()` call, in the
   "only one channel" branch of `draw`, with `self.trail.clear()`.


#### Hover wiring (all three views)

`CursorOverlay.hover_text` exists and is tested, but **nothing calls it** — every
view feeds the search index through `set_curves` and no view connects a mouse
signal, so the hover readout never reaches the screen. Each of Tasks 6, 7 and 8
wires it the same way. In `__init__`:

```python
        self.plot.scene().sigMouseMoved.connect(self._on_hover)
```

and with the other handlers:

```python
    def _on_hover(self, position) -> None:
        """Show the sample under the pointer alongside the cursor readout."""
        hovered = ""
        if self.plot.sceneBoundingRect().contains(position):
            point = self.plot.getPlotItem().getViewBox().mapSceneToView(position)
            hovered = self.overlay.hover_text(point.x(), point.y())
        self._show_readout(hovered)

    def _show_readout(self, hovered: str = "") -> None:
        """Assemble the one readout label from the cursors and the hover."""
        parts = [part for part in (self.overlay.readout(), hovered) if part]
        self.cursors.show_readout("   ·   ".join(parts))
```

One label carries both: the cursors measure the plane, the hover names a real
sample, and neither should hide the other. So `readoutChanged` must route
through the same assembly rather than calling `show_readout` directly — connect
it as

```python
        self.overlay.readoutChanged.connect(lambda _text: self._show_readout())
```

or a cursor move wipes the hover text and vice versa. `hover_text` takes **plot**
coordinates, which `mapSceneToView` returns; the overlay owns any axis
transform.

7. Add the two handlers:

```python
    def _apply_persistence(self) -> None:
        if not self.persistence.enabled:
            self.trail.clear()
            return
        self.trail.configure(
            depth=self.persistence.depth_frames,
            fade=self.persistence.fade_enabled,
            half_life=self.persistence.half_life_captures,
        )

    def _apply_cursors(self) -> None:
        self.overlay.set_enabled(
            x=self.cursors.x_enabled, y=self.cursors.y_enabled
        )
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `QT_QPA_PLATFORM=offscreen python3 -m pytest -q tests/test_gui_analysis_views.py`
Expected: PASS. Then the whole suite:
`QT_QPA_PLATFORM=offscreen python3 -m pytest -q` — expected PASS, no failures.

- [ ] **Step 5: Lint, check the docs build, then commit**

```bash
ruff check . && ruff format --check . && make -C docs strict
git add bitscope/gui/views/xy.py tests/test_gui_analysis_views.py
git commit -m "refactor(gui): move XYView onto the shared trail and cursors

Replaces the ad-hoc persistence XYView carried: GHOSTS = 24 and an opacity
of 0.25 baked into the source, neither reachable from the UI. XYView.persist
and XYView.GHOSTS go with it.

The figure is demoted before the new data is set rather than copied after,
which drops a getData round trip per frame.

No reciprocal in its readout: 1/delta on a voltage axis is not a frequency.

Co-Authored-By: Claude Opus 5 (1M context) <noreply@anthropic.com>"
```

---

### Task 7: Wire `ScopeView` — its first control bar

**Files:**
- Modify: `bitscope/gui/views/scope.py` (`__init__` at lines 38–54; `clear` at
  56–61; `draw` at 63–90)
- Test: `tests/test_gui_views.py` (add a NEW class `TestScopePersistenceAndCursors`
  at the end of the file; there is no `TestScopeView` class — the scope tests are split
  across `TestThrottling`, `TestCurves` and `TestAxisHonesty`, sharing the `view` fixture)

**Interfaces:**
- Consumes: everything from Tasks 3–5.
- Produces: `ScopeView.persistence`, `ScopeView.cursors`, `ScopeView.trail`,
  `ScopeView.overlay` — the same names Task 6 established.

- [ ] **Step 1: Write the failing test**

`tests/test_gui_views.py` has **no** single ScopeView class — its scope tests
are split across `TestThrottling` (line 65), `TestCurves` (96) and
`TestAxisHonesty` (130), all sharing the `view` fixture at line 58, which
returns a `ScopeView`. Add a **new class** at the end of the file, after
`TestMainWindow`, using that same fixture:

```python
class TestScopePersistenceAndCursors:
    """The scope view's trail and cursor overlay."""

    def test_a_frame_is_every_channel(self, view, qtbot):
        """Depth counts frames; two channels make one frame, not two."""
        view.persistence.persist.setChecked(True)
        view.persistence.depth.setValue(3)
        for _ in range(8):
            with qtbot.waitSignal(view.framePainted, timeout=2000):
                view.show_traces(make_traces(channels=("A", "B")))
        assert view.trail.frames == 3
        assert len(view.trail._items) == 6, "three frames of two channels"

    def test_the_trail_keeps_each_channel_its_own_colour(self, view, qtbot):
        view.persistence.persist.setChecked(True)
        for _ in range(3):
            with qtbot.waitSignal(view.framePainted, timeout=2000):
                view.show_traces(make_traces(channels=("A", "B")))
        colours = {item.opts["pen"].color().name() for item in view.trail._items}
        assert len(colours) == 2, f"expected one colour per channel, got {colours}"

    def test_nothing_persists_while_persistence_is_off(self, view, qtbot):
        for _ in range(4):
            with qtbot.waitSignal(view.framePainted, timeout=2000):
                view.show_traces(make_traces(channels=("A",)))
        assert view.trail.frames == 0

    def test_the_legend_does_not_grow_with_the_trail(self, view, qtbot):
        view.persistence.persist.setChecked(True)
        with qtbot.waitSignal(view.framePainted, timeout=2000):
            view.show_traces(make_traces(channels=("A", "B")))
        before = len(view.plot.getPlotItem().legend.items)
        for _ in range(10):
            with qtbot.waitSignal(view.framePainted, timeout=2000):
                view.show_traces(make_traces(channels=("A", "B")))
        assert len(view.plot.getPlotItem().legend.items) == before

    def test_the_cursor_readout_is_seconds_and_volts(self, view, qtbot):
        with qtbot.waitSignal(view.framePainted, timeout=2000):
            view.show_traces(make_traces(channels=("A",)))
        view.cursors.x_cursors.setChecked(True)
        view.cursors.y_cursors.setChecked(True)
        text = view.cursors.readout.text()
        assert "s" in text and "V" in text

    def test_the_scope_readout_carries_a_reciprocal(self, view, qtbot):
        """1/delta on a time axis is a frequency, which is the point of it."""
        with qtbot.waitSignal(view.framePainted, timeout=2000):
            view.show_traces(make_traces(channels=("A",)))
        view.cursors.x_cursors.setChecked(True)
        assert "1/Δ" in view.cursors.readout.text()

    def test_clearing_drops_the_trail(self, view, qtbot):
        view.persistence.persist.setChecked(True)
        for _ in range(3):
            with qtbot.waitSignal(view.framePainted, timeout=2000):
                view.show_traces(make_traces(channels=("A",)))
        view.clear()
        assert view.trail.frames == 0
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `QT_QPA_PLATFORM=offscreen python3 -m pytest -q tests/test_gui_views.py::TestScopePersistenceAndCursors`
Expected: FAIL — `AttributeError: 'ScopeView' object has no attribute 'persistence'`

- [ ] **Step 3: Implement**

In `bitscope/gui/views/scope.py`:

1. Extend the imports:

```python
from PySide6.QtWidgets import QHBoxLayout, QWidget

from bitscope.gui.views.controls import CursorControls, PersistenceControls
from bitscope.gui.views.cursors import CursorOverlay
from bitscope.gui.views.persistence import PersistenceTrail
```

2. In `__init__`, after `self._apply_axis_labels()` and replacing the bare
   `self._layout.addWidget(self.plot)`:

```python
        self.persistence = PersistenceControls()
        self.persistence.changed.connect(self._apply_persistence)
        self.cursors = CursorControls()
        self.cursors.changed.connect(self._apply_cursors)

        self.trail = PersistenceTrail(self.plot.getPlotItem())
        # reciprocal=True: this X axis is time, so 1/delta is a frequency --
        # the measurement a bench scope's cursors exist to make.
        self.overlay = CursorOverlay(
            self.plot.getPlotItem(), x_unit="s", y_unit="V", reciprocal=True
        )
        self.overlay.readoutChanged.connect(self.cursors.show_readout)

        controls = QHBoxLayout()
        controls.addWidget(self.persistence)
        controls.addWidget(self.cursors, 1)
        bar = QWidget()
        bar.setLayout(controls)

        self._layout.addWidget(bar)
        self._layout.addWidget(self.plot, 1)
```

3. In `clear`, add `self.trail.clear()` after the existing curve removal.

4. In `draw`, demote the previous frame **before** the new data is set, and
   register the live curves with the overlay. Insert immediately after the
   stale-channel removal loop and before the per-channel drawing loop:

```python
        if self.persistence.enabled and self._curves:
            previous = []
            for name, curve in self._curves.items():
                xs, ys = curve.getData()
                if xs is not None and len(xs):
                    previous.append((xs, ys, CHANNEL_COLOURS.get(name, "#888888")))
            if previous:
                self.trail.push(previous)
```

   and at the end of `draw`, after the axis-provenance block:

```python
        self.overlay.set_curves(
            [(f"CH{name}", traces[name].seconds, traces[name].volts)
             for name in traces.channels]
        )
```

5. Add the two handlers, identical in shape to Task 6's:
   **Also wire the hover.** `CursorOverlay.hover_text` is otherwise never called
   and the hover readout never reaches the screen. In `__init__`:

```python
        self.plot.scene().sigMouseMoved.connect(self._on_hover)
```

   and add, with the other handlers:

```python
    def _on_hover(self, position) -> None:
        """Show the sample under the pointer alongside the cursor readout."""
        hovered = ""
        if self.plot.sceneBoundingRect().contains(position):
            point = self.plot.getPlotItem().getViewBox().mapSceneToView(position)
            hovered = self.overlay.hover_text(point.x(), point.y())
        self._show_readout(hovered)

    def _show_readout(self, hovered: str = "") -> None:
        """Assemble the one readout label from the cursors and the hover."""
        parts = [part for part in (self.overlay.readout(), hovered) if part]
        self.cursors.show_readout("   ·   ".join(parts))
```

   and connect `readoutChanged` through the assembly rather than straight to
   `show_readout`, or a cursor move wipes the hover text and vice versa:

```python
        self.overlay.readoutChanged.connect(lambda _text: self._show_readout())
```

   `hover_text` takes **plot** coordinates, which `mapSceneToView` returns.


```python
    def _apply_persistence(self) -> None:
        if not self.persistence.enabled:
            self.trail.clear()
            return
        self.trail.configure(
            depth=self.persistence.depth_frames,
            fade=self.persistence.fade_enabled,
            half_life=self.persistence.half_life_captures,
        )

    def _apply_cursors(self) -> None:
        self.overlay.set_enabled(
            x=self.cursors.x_enabled, y=self.cursors.y_enabled
        )
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `QT_QPA_PLATFORM=offscreen python3 -m pytest -q tests/test_gui_views.py`
Expected: PASS. Then the whole suite: `QT_QPA_PLATFORM=offscreen python3 -m pytest -q`.

- [ ] **Step 5: Lint, check the docs build, then commit**

```bash
ruff check . && ruff format --check . && make -C docs strict
git add bitscope/gui/views/scope.py tests/test_gui_views.py
git commit -m "feat(gui): give the scope view persistence and cursors

Its first control bar; it had none. Persistence is most useful here --
jitter, drift and a glitch that fires once in fifty captures are invisible
in a single trace and obvious in a trail.

A frame is every channel, so depth 3 on two channels is six curves and a
trim never cuts a frame in half. The X readout carries 1/delta because this
axis is time, which is the measurement a bench scope's cursors exist for.

Co-Authored-By: Claude Opus 5 (1M context) <noreply@anthropic.com>"
```

---

### Task 8: Wire `SpectrumView`, with the log-mode transform

**Files:**
- Modify: `bitscope/gui/views/spectrum.py` (`__init__` bar at lines 64–102;
  `clear` at 111–117; `draw` at 119–150; `_apply_scale` at 180–183)
- Test: `tests/test_gui_analysis_views.py` (append to `class TestSpectrum`, line 91)

**Interfaces:**
- Consumes: everything from Tasks 3–5.
- Produces: `SpectrumView.persistence`, `.cursors`, `.trail`, `.overlay`.

- [ ] **Step 1: Write the failing test**

Append to `class TestSpectrum` (line 91) in `tests/test_gui_analysis_views.py`.
Its `spectrum` fixture is at line 30. Note `import pytest` and the `tone`
helper are already present at the top of that file:

```python
    def test_the_cursor_readout_is_in_hertz_in_log_mode(self, spectrum, qtbot):
        """pyqtgraph log mode transforms the data (JOURNAL C-18).

        Without the conversion a cursor over a 3 kHz peak reports 3.5 Hz,
        which is the log10 of the frequency wearing the frequency's unit.
        """
        spectrum.logarithmic.setChecked(True)
        with qtbot.waitSignal(spectrum.framePainted, timeout=2000):
            spectrum.show_traces(tone(channels=("A",), frequency_hz=3000.0))
        spectrum.overlay.set_enabled(x=True)
        spectrum.overlay.set_positions(x=(1000.0, 3000.0))
        text = spectrum.cursors.readout.text()
        assert "3.000 kHz" in text, text
        assert "3.477" not in text, "reported log10(Hz) as though it were Hz"

    def test_the_cursor_readout_is_in_hertz_in_linear_mode(self, spectrum, qtbot):
        spectrum.logarithmic.setChecked(False)
        with qtbot.waitSignal(spectrum.framePainted, timeout=2000):
            spectrum.show_traces(tone(channels=("A",), frequency_hz=3000.0))
        spectrum.overlay.set_enabled(x=True)
        spectrum.overlay.set_positions(x=(1000.0, 3000.0))
        assert "3.000 kHz" in spectrum.cursors.readout.text()

    def test_cursors_survive_a_scale_toggle(self, spectrum, qtbot):
        """Toggling log must move the lines, not strand them off screen."""
        with qtbot.waitSignal(spectrum.framePainted, timeout=2000):
            spectrum.show_traces(tone(channels=("A",), frequency_hz=3000.0))
        spectrum.overlay.set_enabled(x=True)
        spectrum.overlay.set_positions(x=(1000.0, 3000.0))
        spectrum.logarithmic.setChecked(not spectrum.logarithmic.isChecked())
        first, second = spectrum.overlay.positions()["x"]
        assert first == pytest.approx(1000.0)
        assert second == pytest.approx(3000.0)

    def test_changing_the_channel_drops_the_trail(self, spectrum, qtbot):
        """A PSD of B behind an FFT of A is meaningless."""
        spectrum.persistence.persist.setChecked(True)
        for _ in range(3):
            with qtbot.waitSignal(spectrum.framePainted, timeout=2000):
                spectrum.show_traces(tone(channels=("A", "B")))
        spectrum.channel.setCurrentText("B")
        assert spectrum.trail.frames == 0

    def test_changing_the_method_drops_the_trail(self, spectrum, qtbot):
        spectrum.persistence.persist.setChecked(True)
        for _ in range(3):
            with qtbot.waitSignal(spectrum.framePainted, timeout=2000):
                spectrum.show_traces(tone(channels=("A",)))
        spectrum.method.setCurrentIndex(1)
        assert spectrum.trail.frames == 0

    def test_the_spectrum_readout_has_no_reciprocal(self, spectrum, qtbot):
        """1/delta on a frequency axis is a time, and not one worth showing."""
        with qtbot.waitSignal(spectrum.framePainted, timeout=2000):
            spectrum.show_traces(tone(channels=("A",)))
        spectrum.cursors.x_cursors.setChecked(True)
        assert "1/Δ" not in spectrum.cursors.readout.text()
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `QT_QPA_PLATFORM=offscreen python3 -m pytest -q tests/test_gui_analysis_views.py -k "cursor or trail or reciprocal"`
Expected: FAIL — `AttributeError: 'SpectrumView' object has no attribute 'overlay'`

- [ ] **Step 3: Implement**

In `bitscope/gui/views/spectrum.py`:

1. Extend the imports as in Task 7 (`QHBoxLayout`, `QWidget` are already
   imported here; add the three view imports).

2. In `__init__`, after the existing `bar` is built and before the plot is added
   to the layout:

```python
        self.persistence = PersistenceControls()
        self.persistence.changed.connect(self._apply_persistence)
        self.cursors = CursorControls()
        self.cursors.changed.connect(self._apply_cursors)

        self.trail = PersistenceTrail(self.plot.getPlotItem())
        # No reciprocal: 1/delta on a frequency axis is a time, and not a
        # measurement anyone reads off a spectrum.
        self.overlay = CursorOverlay(
            self.plot.getPlotItem(), x_unit="Hz", y_unit="dB"
        )
        self.overlay.readoutChanged.connect(self.cursors.show_readout)
        self._apply_cursor_transform()

        second = QHBoxLayout()
        second.addWidget(self.persistence)
        second.addWidget(self.cursors, 1)
        second_bar = QWidget()
        second_bar.setLayout(second)
```

   then add `second_bar` to the layout between `bar` and the plot.

3. Drop the trail when the channel or the method changes. Both combo boxes
   already emit; connect them:

```python
        for combo in (self.channel, self.method):
            combo.currentIndexChanged.connect(self.trail.clear)
```

   Place this **after** `self.trail` exists.

4. Add the transform helper and call it from `_apply_scale`:

```python
    def _apply_cursor_transform(self) -> None:
        """Keep the cursors in hertz while the axis may be in decades.

        pyqtgraph's log mode transforms the data, so a cursor's own coordinate
        is log10 of the frequency (JOURNAL C-18). The overlay is given both
        directions so that it can place a line from a frequency and report a
        frequency from a line --- and so that toggling the scale moves the
        cursors with it rather than stranding them off screen.
        """
        if self.logarithmic.isChecked():
            self.overlay.set_transform(
                to_plot=lambda hz: float(np.log10(hz)) if hz > 0 else 0.0,
                from_plot=lambda decades: float(10.0**decades),
            )
        else:
            self.overlay.set_transform(to_plot=float, from_plot=float)
```

   In `_apply_scale`, the existing body becomes:

```python
    def _apply_scale(self) -> None:
        held = self.overlay.positions().get("x")
        self.plot.setLogMode(x=self.logarithmic.isChecked(), y=False)
        self._apply_cursor_transform()
        # Re-place from the frequencies they held, so toggling the scale moves
        # the cursors with the axis instead of leaving them where the old
        # coordinates put them.
        if held is not None:
            self.overlay.set_positions(x=held)
        self.trail.clear()
        self._place_marker()
        self._apply_range()
```

   The `trail.clear()` is there by deliberate choice, not because of a gap in
   pyqtgraph: `PlotItem.setLogMode` DOES re-transform every existing item, so a
   trail left in place would in fact resolve to the correct positions under
   the new axis. It is cleared anyway because a trail captured under the
   other axis is confusing sitting behind a live trace in this one (corrected
   2026-10-14, final whole-branch review, Finding 1 --- the original wording
   here was the false belief that let the spectrum ghost-doubling bug through
   unnoticed).

5. In `clear`, add `self.trail.clear()`.

6. In `draw`, demote the previous curve before setting the new data — insert
   just before the existing `self._curve.setData(frequencies, ...)` line:

```python
        if self.persistence.enabled:
            previous_x, previous_y = self._curve.getData()
            if previous_x is not None and len(previous_x):
                self.trail.push(
                    [(previous_x, previous_y, CHANNEL_COLOURS.get(name, "#888888"))]
                )
```

   and after `self._curve.setData(...)`:

```python
        self.overlay.set_curves([(f"CH{name}", frequencies, np.maximum(levels, FLOOR_DB))])
```

7. Add `_apply_persistence` and `_apply_cursors`, identical to Task 7's.
   **Also wire the hover.** `CursorOverlay.hover_text` is otherwise never called
   and the hover readout never reaches the screen. In `__init__`:

```python
        self.plot.scene().sigMouseMoved.connect(self._on_hover)
```

   and add, with the other handlers:

```python
    def _on_hover(self, position) -> None:
        """Show the sample under the pointer alongside the cursor readout."""
        hovered = ""
        if self.plot.sceneBoundingRect().contains(position):
            point = self.plot.getPlotItem().getViewBox().mapSceneToView(position)
            hovered = self.overlay.hover_text(point.x(), point.y())
        self._show_readout(hovered)

    def _show_readout(self, hovered: str = "") -> None:
        """Assemble the one readout label from the cursors and the hover."""
        parts = [part for part in (self.overlay.readout(), hovered) if part]
        self.cursors.show_readout("   ·   ".join(parts))
```

   and connect `readoutChanged` through the assembly rather than straight to
   `show_readout`, or a cursor move wipes the hover text and vice versa:

```python
        self.overlay.readoutChanged.connect(lambda _text: self._show_readout())
```

   `hover_text` takes **plot** coordinates, which `mapSceneToView` returns.


- [ ] **Step 4: Run the tests to verify they pass**

Run: `QT_QPA_PLATFORM=offscreen python3 -m pytest -q tests/test_gui_analysis_views.py`
Expected: PASS. Then the whole suite.

- [ ] **Step 5: Lint, check the docs build, then commit**

```bash
ruff check . && ruff format --check . && make -C docs strict
git add bitscope/gui/views/spectrum.py tests/test_gui_analysis_views.py
git commit -m "feat(gui): give the spectrum persistence and cursors

The cursors carry the C-18 conversion in both directions: pyqtgraph's log
mode transforms the data, so a cursor over a 3 kHz peak holds 3.477 and
would report it as 3.5 Hz. Toggling the scale re-places the cursors from
the frequencies they held rather than leaving them at the old coordinates,
and drops the trail, whose ghosts were drawn in those coordinates.

The trail also drops when the channel or the method changes: a Welch PSD of
B behind an FFT of A is meaningless.

Co-Authored-By: Claude Opus 5 (1M context) <noreply@anthropic.com>"
```

---

### Task 9: Clear the views when the acquisition settings change

**Files:**
- Modify: `bitscope/gui/app.py` (`push_settings`, line 212)
- Test: `tests/test_gui_views.py` (the `TestMainWindow` class)

**Interfaces:**
- Consumes: `ThrottledView.clear` (existing).
- Produces: nothing new; a behaviour change.

- [ ] **Step 1: Write the failing test**

Append to `class TestMainWindow` (line 181) in `tests/test_gui_views.py`.
Its `window` fixture is at line 171 and builds a `MainWindow` with
`autostart=False`; `make_traces` is at line 25:

```python
    def test_changing_the_timebase_clears_the_views(self, window, qtbot):
        """A trail drawn at one timebase under a live trace at another is wrong.

        Nothing on screen says the ghosts are at a different scale, so they
        read as data. The settings change is the moment the old frames stop
        meaning anything.
        """
        window.view.persistence.persist.setChecked(True)
        for _ in range(3):
            with qtbot.waitSignal(window.view.framePainted, timeout=2000):
                window.view.show_traces(make_traces(channels=("A",)))
        assert window.view.trail.frames > 0

        window.timebase.samples.setValue(4000)
        assert window.view.trail.frames == 0

    def test_changing_the_window_clears_the_views(self, window, qtbot):
        window.view.persistence.persist.setChecked(True)
        for _ in range(3):
            with qtbot.waitSignal(window.view.framePainted, timeout=2000):
                window.view.show_traces(make_traces(channels=("A",)))
        window.channels.low_v.setValue(-0.75)
        assert window.view.trail.frames == 0
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `QT_QPA_PLATFORM=offscreen python3 -m pytest -q tests/test_gui_views.py -k "clears_the_views"`
Expected: FAIL — `assert 3 == 0`

- [ ] **Step 3: Implement**

In `bitscope/gui/app.py`, `push_settings` currently ends by calling
`self.controller.configure(self.current_settings())`. Add the clear **before**
that call:

This is the COMPLETE method after the change. The two `self.trigger.*` lines
already in it are the couplings `ARCHITECTURE.md` documents --- the trigger level
bounded by the input window, the trigger source restricted to captured channels.
**They must stay.** Dropping them lets an invalid combination reach the driver,
which rejects it mid-run and stops acquisition over a setting; two existing
`TestMainWindow` tests fail if they go.

```python
    def push_settings(self) -> None:
        """Send the controls' combined state to the worker.

        The panels are deliberately ignorant of one another, so the two places
        they interact are resolved here: the trigger level is bounded by the
        input window, and the trigger source is restricted to channels that are
        actually being captured. Both are invalid combinations the driver would
        otherwise reject mid-run, stopping acquisition over a setting.

        Every view is cleared too. A display holding frames captured under the
        previous settings --- a persistence trail at a different timebase, say
        --- is not merely stale but wrong: the old frames are drawn at a
        different scale from the new ones and nothing on screen says so.
        """
        self.trigger.set_window(*self.channels.window_v)
        self.trigger.restrict_sources(self.channels.channels)
        for view in (self.view, *self.extra_views.values()):
            view.clear()
        self.controller.configure(self.current_settings())
```

Only the two-line loop and the docstring's new paragraph are additions; nothing
existing is removed.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `QT_QPA_PLATFORM=offscreen python3 -m pytest -q tests/test_gui_views.py`
Expected: PASS. Then the whole suite.

- [ ] **Step 5: Lint, check the docs build, then commit**

```bash
ruff check . && ruff format --check . && make -C docs strict
git add bitscope/gui/app.py tests/test_gui_views.py
git commit -m "fix(gui): clear the views when the acquisition settings change

push_settings cleared nothing, which was harmless while each view held one
live trace and is wrong once they hold a persistence trail: the old frames
are drawn at a different scale from the new ones and nothing on screen says
so.

Co-Authored-By: Claude Opus 5 (1M context) <noreply@anthropic.com>"
```

---

### Task 10: Documentation, decision record, and the figures

**This task's prescribed text below was written before Tasks 6--9 ran, and is
now incomplete.** Tasks 6--9 changed what is true, and the documentation must
record what the code does now, not what the plan expected. Fold these in:

- **The hover readout is wired, and shares one label with the cursors.** No task
  originally connected `hover_text` to a mouse signal; all three views now
  connect `scene().sigMouseMoved` and join the two readouts with a separator.
  The design's split still holds and is worth stating: the drag cursors never
  snap because they measure the plane, the hover always snaps because it names a
  real sample.
- **Ghosts sit behind the live curves at `zValue(-1)`.** They were painting over
  them, contradicting `persistence.py`'s own docstring.
- **`CursorOverlay.retarget` swaps the coordinate transform atomically.** The
  spectrum's log toggle changed the transform while the cursor lines still held
  the old coordinates, and a signal arriving in that window raised
  `OverflowError` --- Qt swallows exceptions in signal handlers, so the suite
  stayed green while stderr collected a traceback on every toggle.
- **A known limitation to record, deliberately not fixed:** a capture already in
  flight when the settings change is still drawn after the views are cleared,
  because `AcquisitionWorker._capture_once` reads the settings once and then
  blocks for the whole capture. One frame at the old scale lands, and with
  persistence on it becomes one ghost that lingers until it ages out. Fixing it
  needs a settings generation stamped onto each capture and checked by the
  views, which changes the `traceReady` contract three views depend on. Put it
  in `PLAN.md`'s M5 outcome as an exit criterion deliberately not met, the way
  this repository records the others.

**Figure sizes are confirmed good.** The second control row renders cleanly and
unclipped at both 1200x700 and 1500x900 --- checked on hardware before this task
was dispatched, so the layout risk the spec flagged did not materialise. Do not
resize the figures.

**Two corrections for `JOURNAL.md`'s log**, both of which cost real time and are
the kind this repository keeps:

- **C-35** --- a fix whose stated cause its own evidence refuted. An implementer
  added a one-shot `autoRange()` to `XYView` to make a cursor test pass, blaming
  the aspect lock. With the aspect lock *off* the range was stuck too, so the
  real condition was "never shown"; and because `clear()` reset its flag, Task 9
  then made it fire on every settings change, discarding the user's zoom in one
  view out of three. The repo already had the right answer: its own test fixture
  sets an explicit range on an un-shown widget. Reusable lesson: a workaround in
  production code to satisfy a test-environment artifact earns its scrutiny, and a
  comment asserting a mechanism should be checked against the measurement.
- **C-36** --- a bug six tests and a full review walked past, because Qt swallows
  it. The `OverflowError` above raised on every linear-to-log toggle and the
  suite stayed green. It surfaced only from driving the control by hand with
  `sys.excepthook` installed. Reusable lesson: a Qt signal handler is a place
  where exceptions go to die, so a test that exercises one proves less than it
  appears to; assert on an installed excepthook when the path matters.


**Files:**
- Modify: `.claude/ARCHITECTURE.md` ("Displays" section)
- Modify: `.claude/DECISIONS.md` (new D-0025, newest first, above D-0024)
- Modify: `.claude/PLAN.md` (M5 row and a new "M5 outcome" section)
- Modify: `docs/gui.rst` (the optional-displays prose and the X/Y caption)
- Modify: `docs/status.rst` (the phase row; move anything answered out of
  "Still open")
- Modify: `spike/shoot_gui_figures.py` (turn persistence on for the X/Y figure)
- Regenerate: `docs/_static/gui_m3_scope.png`, `gui_m4_spectrum.png`,
  `gui_m4_views.png`, `gui_m4_xy.png`

**Interfaces:**
- Consumes: the finished feature.
- Produces: nothing code depends on.

- [ ] **Step 1: Write D-0025**

Insert into `.claude/DECISIONS.md` immediately **above** the `## D-0024` heading:

```markdown
## D-0025 — Persistence lives per view, and fades by half-life

**Status:** Accepted

**Context:** `XYView` had persistence with its depth and opacity baked into the
source; the scope view, where it matters most, had none. Adding it to three
views raised two questions: where the controls live, and how the trail fades.

**Decision:** Each view owns a `PersistenceTrail` and a `CursorOverlay` and
carries its own controls in a second row of its control bar. The trail fades
exponentially, by a half-life in captures, rather than as a linear ramp to zero
across the depth.

**Consequences:** The depth and the fade rate are independent — a half-life
says how fast a trace dims however many are kept, whereas a linear ramp is
defined over the whole trail, so changing the depth re-scales the brightness of
everything already on screen. The cost is that the oldest frame is never quite
invisible; what removes it is the depth.

Nothing went into `ThrottledView`, which stays a small contract that does not
import pyqtgraph — the waterfall would otherwise inherit machinery it must not
use. Rejected: a single shared persistence panel in the side column, which
contradicts the per-view control bars every other display uses and would fight
the 300 px fixed width.

Persistence and cursors were both kept off the waterfall (2026-09-28, bench
owner): it is already a history display, and its data is an image rather than a
curve, so cursors there would need a second implementation.
```

- [ ] **Step 2: Update ARCHITECTURE and PLAN**

In `.claude/ARCHITECTURE.md`, in the "Displays" section, after the view table,
add:

```markdown
**Persistence and cursors are per view, and only on the curve views.**
`ScopeView`, `SpectrumView` and `XYView` each own a `PersistenceTrail`
(`views/persistence.py`) and a `CursorOverlay` (`views/cursors.py`), with the
shared controls from `views/controls.py` in a second control-bar row. The
fade curve (`views/fade.py`) and the readout maths (`views/readout.py`) are
pure and import no Qt, so they are tested without a plot.

A trail stores **frames**, not curves: one frame is a capture's worth of
curves, so a depth means the same thing with one channel enabled or two.
Opacity is `0.5 · 2^(-age/half_life)` with fade on and a flat 0.25 with it off
(D-0025). Measured 2026-09-28: 128 frames of 12 000 points on two channels
costs 7.1 ms a frame against a 33 ms budget at 30 Hz — the cost is in having a
trail at all, not in its depth, so the 200-frame ceiling is set by memory.

The drag cursors never snap to samples; the hover readout always does. The
first measure the plane and must go where they are put, the second inspects the
data and must name a real sample.

The waterfall has neither, deliberately (D-0025).
```

In `.claude/PLAN.md`, change the M5 row's state from `next` to `✅ complete`,
and add an `### M5 outcome` section after the milestone table:

```markdown
### M5 outcome

Persistence landed as D-0015 specified — overlaid lines at low opacity, not a
density heatmap — with the depth and the fade rate exposed as controls rather
than baked in, and with cursors added to the milestone at the bench owner's
request (2026-09-28).

Exit criteria **not** met, deliberately: the waterfall has neither persistence
nor cursors. It is already a history display, and its data is an image rather
than a curve, so a cursor there needs a second implementation. Recorded in
D-0025 rather than left as an omission.
```

- [ ] **Step 3: Update the published docs**

In `docs/gui.rst`, extend the "What is built" paragraph to mention persistence
and cursors, and add to the optional-displays section:

```rst
Every curve display --- the scope, the spectrum and X/Y --- carries a second
row of controls for **persistence** and **cursors**.

**Persist** keeps recent frames on screen behind the live trace, which is how
jitter, drift and a glitch that fires once in fifty captures become visible at
all. **Depth** sets how many frames are kept. **Fade** dims the older ones, and
**half-life** says how fast: a frame halves in brightness every that many
captures, so a short half-life over a deep history gives a bright recent core
over a faint trail. The fade is exponential rather than a ramp across the depth
so that the two controls are independent --- changing the depth does not
re-scale the brightness of everything on screen.

**Cursors** places two draggable lines on each axis you enable, and reads out
both positions and their separation. On the scope, where the horizontal axis is
time, it also shows 1/Δ --- the frequency corresponding to the interval, which
is how a period is measured off a screen. The cursors are continuous: they go
exactly where you put them and never snap to a sample, because a measurement
quantised to the sample grid would change with the sample rate.

Hovering anywhere over a plot reports the **nearest sample** and which channel
it belongs to. That one does snap, because it is naming a real measurement
rather than measuring the plane.

A settings change clears every display. Frames captured under a different
timebase are drawn at a different scale from the live trace, and nothing on
screen would say so.
```

In `docs/status.rst`, update the phase row for M5 and move any persistence
question out of "Still open" into "Settled".

- [ ] **Step 4: Re-shoot the figures**

The X/Y figure shows the old single `Persist` checkbox, and all four now show a
control row that did not exist. In `spike/shoot_gui_figures.py`, add a
`persistence` field to `Figure` so the X/Y shot demonstrates a trail:

```python
    #: Persistence for this figure: (depth, fade, half_life), or None for off.
    persistence: tuple[int, bool, float] | None = None
```

Set `persistence=(24, True, 8.0)` on the `xy` figure, and in `_apply` add:

```python
    if figure.persistence is not None:
        depth, fade, half_life = figure.persistence
        window.xy.persistence.persist.setChecked(True)
        window.xy.persistence.depth.setValue(depth)
        window.xy.persistence.fade.setChecked(fade)
        window.xy.persistence.half_life.setValue(half_life)
```

Then, with the instrument attached, the generator looped to channel A and
channel B grounded, and **the GUI closed**:

```bash
python3 spike/shoot_gui_figures.py
```

Inspect all four PNGs before committing. Check specifically that the second
control row is legible and not clipped at each figure's width — if the row
overflows, that is the layout risk the spec flagged, and it must be reported
rather than shipped.

- [ ] **Step 5: Full verification, then commit**

```bash
for e in esb311 esb312 esb313; do
  QT_QPA_PLATFORM=offscreen ~/miniforge3/envs/$e/bin/python3 -m pytest -q
done
QT_QPA_PLATFORM=offscreen python3 -m pytest -q -m gui
ruff check . && ruff format --check .
make -C docs strict
```

With the instrument attached and the GUI closed:

```bash
QT_QPA_PLATFORM=offscreen python3 -m pytest -q -m "gui and hardware"
```

Then:

```bash
git add .claude/ARCHITECTURE.md .claude/DECISIONS.md .claude/PLAN.md \
        docs/gui.rst docs/status.rst docs/_static/gui_*.png \
        spike/shoot_gui_figures.py
git commit -m "docs: record persistence and cursors, and re-shoot the figures

D-0025 for the two design choices with real alternatives: per-view controls
rather than a shared panel, and an exponential fade by half-life rather than
a linear ramp over the depth, so that depth and fade stay independent.

PLAN M5 closed, with the waterfall's exclusion recorded as a deliberately
unmet criterion rather than left as an omission.

Figures re-shot: all four now carry a control row that did not exist, and
the X/Y figure shows a fading trail rather than the old single checkbox.

Co-Authored-By: Claude Opus 5 (1M context) <noreply@anthropic.com>"
```

- [ ] **Step 6: Write the journal entry**

Append a session entry to `.claude/JOURNAL.md` above the `## Corrections log`
heading, covering what was built, the frame-time measurement, and anything that
went wrong during implementation. If a correction was made — a test that
asserted the wrong thing, a trap hit — add it to the corrections log as C-35 and
onwards. Commit separately as `docs: journal the persistence and cursor work`.

---

## Self-review

**Spec coverage.** Every section of the design maps to a task: components →
Tasks 1–5 (split four ways rather than two, so the pure maths is genuinely
testable without Qt, which is what the spec promised); layout → Tasks 6–8; fade
→ Task 1; clearing the trail → Tasks 6–9; cursors and the no-snap rule →
Task 4; the log-mode conversion → Tasks 4 and 8; ghosts and the legend →
Tasks 3 and 7; cost → recorded in Task 3's constant and Task 10's ARCHITECTURE
entry; migration → Task 6; testing → throughout; decision record → Task 10.

**Deviation from the spec, deliberate.** The spec named two new modules;
this plan creates four. `persistence.py` and `cursors.py` both import
pyqtgraph, so the spec's promise that the opacity maths and readout formatting
are "tested without Qt" could not have been kept as written. `fade.py` and
`readout.py` hold that logic with no Qt import.

**Type consistency.** `PersistenceTrail.push` takes `(xs, ys, colour)` in
Tasks 3, 6, 7 and 8. `CursorOverlay` is constructed with keyword-only
`x_unit` / `y_unit` / `reciprocal` in Tasks 4, 6, 7 and 8. The four view
attributes are `persistence`, `cursors`, `trail`, `overlay` in Tasks 6–9.
`ghost_opacity(age, *, fade, half_life)` is called identically in Tasks 1 and 3.
`nearest_point` returns `(label, x, y) | None` in Tasks 2 and 4.

**Known risk carried into execution.** Three views each gain a second control
row of seven-plus widgets. Task 10 Step 4 makes checking for overflow an
explicit gate rather than something noticed after the figures are committed.
