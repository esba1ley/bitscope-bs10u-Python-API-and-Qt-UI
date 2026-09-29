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
        for key, fraction in zip((f"{axis}1", f"{axis}2"), INITIAL_FRACTIONS, strict=True):
            self._lines[key].setPos(low + span * fraction)

    def _emit_readout(self) -> None:
        self.readoutChanged.emit(self.readout())
