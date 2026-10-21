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

import math
from collections.abc import Callable, Sequence
from typing import TYPE_CHECKING

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import QObject, Qt, Signal

from bitscope.gui.views.readout import axis_readout, format_si, nearest_point

if TYPE_CHECKING:
    from numpy.typing import NDArray

#: Pen for the cursors, deliberately not a channel colour --- a cursor belongs
#: to the plot rather than to a trace, and colouring it like one would imply
#: that it did not.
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
    x_prefixed, y_prefixed : bool, optional
        Whether each axis's readings take an SI prefix. True by default. A
        decibel axis must opt out --- it is already logarithmic, and a prefix
        on it reads as "millidecibels", which is not a unit any bench
        instrument shows.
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
        x_prefixed: bool = True,
        y_prefixed: bool = True,
        parent: QObject | None = None,
    ):
        super().__init__(parent)
        self._plot = plot
        self._units = {"x": x_unit, "y": y_unit}
        self._reciprocal = reciprocal
        self._prefixed = {"x": x_prefixed, "y": y_prefixed}
        self._curves: list[tuple[str, NDArray[np.floating], NDArray[np.floating]]] = []
        self._search_curves: list[tuple[str, NDArray[np.floating], NDArray[np.floating]]] = []
        self._to_plot: Callable[[float], float] = _identity
        self._from_plot: Callable[[float], float] = _identity
        self._enabled = {"x": False, "y": False}
        #: Whether each axis has ever been placed. Guards `_place_initially`
        #: so that re-enabling a hidden pair never moves it (Finding 2).
        self._placed = {"x": False, "y": False}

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

    def retarget(
        self, to_plot: Callable[[float], float], from_plot: Callable[[float], float]
    ) -> None:
        """Swap the coordinate transform, keeping the cursors where they are.

        The cursors' positions are read in the OLD data units, the transform is
        replaced, and they are re-placed in the NEW plot coordinates as one
        operation. Done in separate steps the transform disagrees with the line
        coordinates for a moment, and any signal arriving in that window reads a
        frequency as a decade exponent --- ``from_plot`` already being
        ``10**decades`` while a line still holds a raw hertz value is exactly
        the shape of the ``OverflowError`` this guards against (JOURNAL
        C-18). The lines' own signals are blocked for the swap so that moving
        them cannot re-enter ``_emit_readout`` in that window; one readout
        is emitted at the end instead.

        Parameters
        ----------
        to_plot : callable
            Data units to plot coordinates.
        from_plot : callable
            Plot coordinates back to data units.
        """
        held = self.positions().get("x")
        lines = list(self._lines.values())
        for line in lines:
            line.blockSignals(True)
        try:
            self._to_plot, self._from_plot = to_plot, from_plot
            self._rebuild_search_curves()
            if held is not None:
                first, second = held
                self._lines["x1"].setPos(self._to_plot(first))
                self._lines["x2"].setPos(self._to_plot(second))
        finally:
            for line in lines:
                line.blockSignals(False)
        self._emit_readout()

    def set_enabled(self, *, x: bool | None = None, y: bool | None = None) -> None:
        """Show or hide each axis's pair. ``None`` leaves that axis alone.

        Positions survive hiding. A pair is placed at its initial split only
        the first time that axis is ever shown; a later re-enable leaves the
        cursors exactly where they were, so hiding a pair to see the trace
        underneath and showing it again does not lose a measurement.
        """
        for axis, wanted in (("x", x), ("y", y)):
            if wanted is None or wanted == self._enabled[axis]:
                continue
            self._enabled[axis] = wanted
            if wanted and not self._placed[axis]:
                self._place_initially(axis)
                self._placed[axis] = True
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
        curves : sequence of tuple
            One ``(label, xs, ys)`` per curve, in **data** units.
        """
        self._curves = list(curves)
        self._rebuild_search_curves()
        self._restrand()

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
                first, second = self._safe_from_plot(first), self._safe_from_plot(second)
            found[axis] = (float(first), float(second))
        return found

    def _safe_from_plot(self, value: float) -> float:
        """Apply :attr:`_from_plot` without raising on an extreme plot value.

        A line is draggable to anywhere in the view, and in log mode
        ``from_plot`` is ``10**decades`` --- dragged (or caught mid-``retarget``)
        far enough, that overflows a float. :func:`~bitscope.gui.views.readout.
        format_si` already renders a non-finite value as ``"--"``, so falling
        back to an infinity of the right sign is a nonsense reading, not a
        crash out of a mouse drag.
        """
        try:
            return self._from_plot(value)
        except OverflowError:
            return math.inf if value >= 0 else -math.inf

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
        """Build the current readout: one line per enabled axis."""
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
                    prefixed=self._prefixed[axis],
                )
            )
        return "    ".join(lines)

    def hover_text(self, x: float, y: float) -> str:
        """Describe the sample nearest ``(x, y)``, given in plot coordinates.

        The search itself runs in **plot** coordinates --- "nearest on screen"
        is only meaningful there. Under a log transform ``viewRange()`` is in
        decades while the curves are in hertz; searching with hertz-domain
        distances against a decades-per-pixel scale picks the wrong sample
        even when the pointer sits right next to the correct one (JOURNAL
        C-18). ``self._search_curves`` holds the same curves with x already
        converted to plot coordinates for exactly this search; the label and
        y are unaffected, so the winning sample is mapped back to its
        original data-unit x before formatting.
        """
        view = self._plot.getViewBox()
        (left, right), (bottom, top) = view.viewRange()
        width, height = view.width() or 1, view.height() or 1
        x_span, y_span = abs(right - left), abs(top - bottom)
        if x_span <= 0 or y_span <= 0:
            # A collapsed view range has no meaningful per-pixel scale --
            # nearest_point would raise. There is nothing to hover onto.
            return ""
        found = nearest_point(
            self._search_curves,
            x,
            y,
            x_span / width,
            y_span / height,
        )
        if found is None:
            return ""
        label, plot_x, sample_y = found
        sample_x = self._data_x_for(label, plot_x, sample_y)
        return (
            f"{label}   {format_si(sample_x, self._units['x'], prefixed=self._prefixed['x'])}"
            f"   {format_si(sample_y, self._units['y'], prefixed=self._prefixed['y'])}"
        )

    # -- internals ---------------------------------------------------------

    def _rebuild_search_curves(self) -> None:
        """Rebuild the plot-coordinate index used by :meth:`hover_text`.

        Without a transform the plot's own coordinates equal data units, so
        the data curves are reused directly rather than walking every sample
        in Python --- a capture can carry thousands of points per channel at
        many frames a second, and two of this overlay's three callers never
        set a transform at all.
        """
        if self._to_plot is _identity:
            self._search_curves = self._curves
            return
        self._search_curves = [
            (label, np.asarray([self._to_plot(float(value)) for value in xs]), ys)
            for label, xs, ys in self._curves
        ]

    def _data_x_for(self, label: str, plot_x: float, sample_y: float) -> float:
        """Map a sample found by searching :attr:`_search_curves` back to data x.

        ``nearest_point`` returns whatever x it was given, which under a
        transform is the plot-coordinate value, not the original data value
        the readout must show. Matching on the exact value pair --- both are
        taken unmodified from the same arrays the search used --- recovers
        the corresponding sample from :attr:`_curves`.
        """
        if self._to_plot is _identity:
            return plot_x
        for (search_label, plot_xs, plot_ys), (_, data_xs, _) in zip(
            self._search_curves, self._curves, strict=True
        ):
            if search_label != label:
                continue
            matches = np.nonzero((plot_xs == plot_x) & (plot_ys == sample_y))[0]
            if len(matches):
                return float(data_xs[matches[0]])
        return self._from_plot(plot_x)

    def _place_initially(self, axis: str) -> None:
        view = self._plot.getViewBox()
        low, high = view.viewRange()[0 if axis == "x" else 1]
        span = high - low
        for key, fraction in zip((f"{axis}1", f"{axis}2"), INITIAL_FRACTIONS, strict=True):
            self._lines[key].setPos(low + span * fraction)

    def _restrand(self) -> None:
        """Re-place a pair whose held positions have drifted entirely off screen.

        A pair is placed once, at first show, at a fraction of whatever view
        range exists at that moment --- which on a view with no data yet (a
        ``ScopeView`` ticked on before the first capture) is an arbitrary
        default range. The first real capture then auto-ranges the plot to the
        data, and a pair placed under the old range can land nowhere near the
        new one, with no recovery but a manual zoom (Finding 6, final review).
        Redraw is the only reliable moment to notice, since it runs after the
        view has auto-ranged against the newest data --- so this is called
        from :meth:`set_curves` rather than from :meth:`set_enabled`.

        A pair is stranded when **neither** line is inside the current range.
        That covers both a pair shifted wholly to one side and a pair that
        brackets the view with one line beyond each edge --- which is what a
        real ``ScopeView`` produces, since a pair ticked on before any data
        sits either side of zero and the first capture shrinks the view to
        microseconds between them. A pair with one line still visible is left
        alone; it is reachable.

        **An axis the operator has zoomed is left alone too, however far off
        screen its cursors are.** This recovers from the view moving by
        itself; a zoom is not that. The operator may have parked a cursor as a
        reference and zoomed elsewhere to look at something, and snapping it
        back on the next capture would undo a deliberate act --- the same rule
        that makes the drag cursors refuse to snap to samples. pyqtgraph turns
        auto-range off for an axis the user has zoomed or panned, which is what
        tells the two cases apart. Note it reports that state as ``True``,
        ``False`` *or a float* (the auto-range fraction), so this tests
        truthiness rather than identity.
        """
        view = self._plot.getViewBox()
        (left, right), (bottom, top) = view.viewRange()
        bounds = {"x": (left, right), "y": (bottom, top)}
        auto = view.autoRangeEnabled()
        ranging = {"x": bool(auto[0]), "y": bool(auto[1])}
        moved = False
        for axis in ("x", "y"):
            if not self._enabled[axis] or not self._placed[axis]:
                continue
            if not ranging[axis]:
                continue
            low, high = bounds[axis]
            first = self._lines[f"{axis}1"].value()
            second = self._lines[f"{axis}2"].value()
            if not any(low <= value <= high for value in (first, second)):
                self._place_initially(axis)
                moved = True
        if moved:
            self._emit_readout()

    def _emit_readout(self) -> None:
        self.readoutChanged.emit(self.readout())
