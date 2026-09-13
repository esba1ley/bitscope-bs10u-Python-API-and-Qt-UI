"""The time-domain display.

Deliberately dumb: it is handed a :class:`~bitscope.scope.TraceSet` and draws
it. It does not know what a capture is, does not decide when the next one
happens, and never touches the instrument.

Why it throttles
----------------
The worker emits every trace it captures. At the measured 14 captures per second
that is already more than a person can read, and the rate is expected to rise;
redrawing per trace would spend the GUI thread on frames nobody sees. The view
therefore keeps only the most recent trace and repaints on its own timer,
dropping whatever arrived in between. Acquisition rate and display rate are
independent --- the capture counter in the status bar still shows every capture,
so dropped frames never look like dropped data.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pyqtgraph as pg
from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import QVBoxLayout, QWidget

if TYPE_CHECKING:
    from bitscope.scope import TraceSet

#: Display refresh, in frames per second. Fast enough to look continuous,
#: slow enough that the GUI thread is mostly idle.
DEFAULT_REFRESH_HZ = 30.0

#: One colour per channel. Chosen to stay distinguishable for the most common
#: form of colour blindness, where red and green do not.
CHANNEL_COLOURS = {"A": "#1f77b4", "B": "#ff9f1c"}


class ScopeView(QWidget):
    """A time-domain plot of one or both analog channels.

    Parameters
    ----------
    refresh_hz : float
        Repaint rate. Traces arriving faster than this are dropped rather than
        queued.
    parent : QWidget, optional
        Parent widget.

    Attributes
    ----------
    framePainted : Signal
        Emitted after each repaint. Chiefly so tests can wait for one rather
        than sleeping.
    """

    framePainted = Signal()

    def __init__(self, refresh_hz: float = DEFAULT_REFRESH_HZ, parent: QWidget | None = None):
        super().__init__(parent)
        if refresh_hz <= 0:
            raise ValueError(f"refresh_hz must be positive, got {refresh_hz}")

        self._pending: TraceSet | None = None
        self._curves: dict[str, pg.PlotDataItem] = {}
        self._volts_are_absolute = False
        self._seconds_are_absolute = False
        #: Traces received but never drawn, because a newer one replaced them.
        self.dropped = 0
        #: Frames actually painted.
        self.painted = 0

        self.plot = pg.PlotWidget()
        self.plot.setBackground(None)
        self.plot.showGrid(x=True, y=True, alpha=0.3)
        self.plot.addLegend(offset=(-10, 10))
        self._trigger_line = pg.InfiniteLine(
            pos=0.0, angle=90, pen=pg.mkPen("#d62728", width=1, style=pg.QtCore.Qt.DashLine)
        )
        self.plot.addItem(self._trigger_line)
        self._apply_axis_labels()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.plot)

        self._timer = QTimer(self)
        self._timer.setInterval(int(1000 / refresh_hz))
        self._timer.timeout.connect(self._repaint)
        self._timer.start()

    # -- input -------------------------------------------------------------

    def show_traces(self, traces: TraceSet) -> None:
        """Accept a trace set for display at the next repaint.

        Connect this to the worker's ``traceReady``. Returns immediately; the
        drawing happens on the refresh timer.

        Parameters
        ----------
        traces : TraceSet
        """
        if self._pending is not None:
            self.dropped += 1
        self._pending = traces

    def clear(self) -> None:
        """Remove every curve and discard anything pending."""
        self._pending = None
        for curve in self._curves.values():
            self.plot.removeItem(curve)
        self._curves.clear()

    # -- painting ----------------------------------------------------------

    def _repaint(self) -> None:
        traces, self._pending = self._pending, None
        if traces is None:
            return

        stale = set(self._curves) - set(traces.channels)
        for name in stale:
            self.plot.removeItem(self._curves.pop(name))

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

            # The flags are per-trace rather than global because they are a
            # property of the calibration in force, which can change under us
            # once the bench session lands.
            self._set_axis_provenance(trace.volts_are_absolute, trace.seconds_are_absolute)

        self.painted += 1
        self.framePainted.emit()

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
