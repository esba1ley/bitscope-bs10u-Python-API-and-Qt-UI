"""The time-domain display.

Deliberately dumb: it is handed a :class:`~bitscope.scope.TraceSet` and draws
it. It does not know what a capture is, does not decide when the next one
happens, and never touches the instrument.

Throttling, frame counting and the refresh timer live in
:class:`~bitscope.gui.views.base.ThrottledView`, which every display shares.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pyqtgraph as pg
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QWidget

from bitscope.gui.views.base import CHANNEL_COLOURS, DEFAULT_REFRESH_HZ, ThrottledView
from bitscope.gui.views.controls import CursorControls, PersistenceControls
from bitscope.gui.views.cursors import CursorOverlay
from bitscope.gui.views.persistence import PersistenceTrail

if TYPE_CHECKING:
    from bitscope.scope import TraceSet

__all__ = ["CHANNEL_COLOURS", "DEFAULT_REFRESH_HZ", "ScopeView"]


class ScopeView(ThrottledView):
    """A time-domain plot of one or both analog channels.

    Parameters
    ----------
    refresh_hz : float
        Repaint rate.
    parent : QWidget, optional
    """

    def __init__(self, refresh_hz: float = DEFAULT_REFRESH_HZ, parent: QWidget | None = None):
        super().__init__(refresh_hz, parent)

        self._curves: dict[str, pg.PlotDataItem] = {}
        self._volts_are_absolute = False
        self._seconds_are_absolute = False

        self.plot = pg.PlotWidget()
        self.plot.setBackground(None)
        self.plot.showGrid(x=True, y=True, alpha=0.3)
        self.plot.addLegend(offset=(-10, 10))
        self._trigger_line = pg.InfiniteLine(
            pos=0.0, angle=90, pen=pg.mkPen("#d62728", width=1, style=Qt.PenStyle.DashLine)
        )
        self.plot.addItem(self._trigger_line)
        self._apply_axis_labels()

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
        self.overlay.readoutChanged.connect(lambda _text: self._show_readout())
        self.plot.scene().sigMouseMoved.connect(self._on_hover)

        controls = QHBoxLayout()
        controls.addWidget(self.persistence)
        controls.addWidget(self.cursors, 1)
        bar = QWidget()
        bar.setLayout(controls)

        self._layout.addWidget(bar)
        self._layout.addWidget(self.plot, 1)

    def clear(self) -> None:
        """Remove every curve and discard anything pending."""
        super().clear()
        for curve in self._curves.values():
            self.plot.removeItem(curve)
        self._curves.clear()
        self.trail.clear()
        self.overlay.set_curves([])

    def draw(self, traces: TraceSet) -> None:
        """Plot each captured channel against time."""
        for name in set(self._curves) - set(traces.channels):
            self.plot.removeItem(self._curves.pop(name))

        if self.persistence.enabled and self._curves:
            previous = []
            for name, curve in self._curves.items():
                # getOriginalDataset(), not getData(): harmless here since
                # this view never enables a pyqtgraph axis transform, but
                # getData() returns the DISPLAY dataset and would silently
                # double-transform a ghost the day this view gains one
                # (Finding 1, final review --- see spectrum.py, which did).
                xs, ys = curve.getOriginalDataset()
                if xs is not None and len(xs):
                    previous.append((xs, ys, CHANNEL_COLOURS.get(name, "#888888")))
            if previous:
                self.trail.push(previous)

        for name in traces.channels:
            trace = traces[name]
            curve = self._curves.get(name)
            if curve is None:
                curve = self.plot.plot(
                    pen=pg.mkPen(CHANNEL_COLOURS.get(name, "#888888"), width=1),
                    name=f"CH{name}",
                )
                self._curves[name] = curve
            curve.setData(trace.seconds, trace.volts)

        # The flags are per-trace -- a channel whose gain has not been
        # established is untraceable while the other channel is not (D-0022) --
        # but there is one Y axis for both. So the label takes the conservative
        # answer over every trace drawn, the same rule
        # :attr:`~bitscope.scope.Scope.volts_are_absolute` applies at the
        # device level. Set inside the loop, it reported whichever channel was
        # drawn last, which sorting makes "B".
        if traces.channels:
            self._set_axis_provenance(
                all(traces[name].volts_are_absolute for name in traces.channels),
                all(traces[name].seconds_are_absolute for name in traces.channels),
            )

        self.overlay.set_curves(
            [
                (f"CH{name}", traces[name].seconds, traces[name].volts)
                for name in traces.channels
            ]
        )

    def _set_axis_provenance(self, volts_absolute: bool, seconds_absolute: bool) -> None:
        if (volts_absolute, seconds_absolute) == (
            self._volts_are_absolute,
            self._seconds_are_absolute,
        ):
            return
        self._volts_are_absolute = volts_absolute
        self._seconds_are_absolute = seconds_absolute
        self._apply_axis_labels()

    def _apply_axis_labels(self) -> None:
        """Label the axes, saying plainly when a scale is not traceable.

        An uncalibrated axis that looks calibrated is worse than no reading at
        all, so the qualifier is in the axis label itself rather than tucked
        into a tooltip.
        """
        # Units are given in both cases, so pyqtgraph can pick SI prefixes and
        # the axis reads "ms" rather than "(x0.001)". The numbers really are
        # volts and seconds; what is in doubt is whether the scale is traceable
        # to a reference, and that is what the qualifier in the label says.
        volts = "volts" if self._volts_are_absolute else "volts (uncalibrated)"
        seconds = (
            "time from trigger"
            if self._seconds_are_absolute
            else "time from trigger (uncalibrated)"
        )
        self.plot.setLabel("left", volts, units="V")
        self.plot.setLabel("bottom", seconds, units="s")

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
        self.overlay.set_enabled(x=self.cursors.x_enabled, y=self.cursors.y_enabled)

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
