"""What every display shares: a trace to draw, and a refresh slower than it arrives.

The worker emits every capture. No display wants them all --- at the measured
rate that is already more than a person can read, and each view does real work
per frame (an FFT, a raster update). So every view keeps only the **most
recent** trace set and repaints on its own timer, dropping whatever arrived in
between.

Dropping frames is not dropping data: the capture counter in the status bar
counts captures, and ``ThrottledView.dropped`` counts frames, separately,
so the two are never confused.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import QVBoxLayout, QWidget

if TYPE_CHECKING:
    from bitscope.scope import TraceSet

#: Display refresh, in frames per second. Fast enough to look continuous, slow
#: enough that the GUI thread is mostly idle.
DEFAULT_REFRESH_HZ = 30.0

#: One colour per channel. Chosen to stay distinguishable under the most common
#: form of colour blindness, where red and green do not.
CHANNEL_COLOURS = {"A": "#1f77b4", "B": "#ff9f1c"}


class ThrottledView(QWidget):
    """A display fed trace sets faster than it intends to draw them.

    Subclasses implement :meth:`draw`. They do not manage the timer, the
    pending trace or the counters.

    Parameters
    ----------
    refresh_hz : float
        Repaint rate. Traces arriving faster than this are dropped rather than
        queued.
    parent : QWidget, optional

    Attributes
    ----------
    framePainted : Signal
        Emitted after each repaint. Chiefly so tests can wait for one rather
        than sleeping.
    dropped : int
        Traces received but never drawn, because a newer one replaced them.
    painted : int
        Frames actually drawn.
    """

    framePainted = Signal()

    def __init__(self, refresh_hz: float = DEFAULT_REFRESH_HZ, parent: QWidget | None = None):
        super().__init__(parent)
        if refresh_hz <= 0:
            raise ValueError(f"refresh_hz must be positive, got {refresh_hz}")

        self._pending: TraceSet | None = None
        self.dropped = 0
        self.painted = 0

        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)

        self._timer = QTimer(self)
        self._timer.setInterval(int(1000 / refresh_hz))
        self._timer.timeout.connect(self._repaint)
        self._timer.start()

    # -- input -------------------------------------------------------------

    def show_traces(self, traces: TraceSet) -> None:
        """Accept a trace set for display at the next repaint.

        Connect this to the worker's ``traceReady``. It returns immediately;
        the drawing happens on the refresh timer.

        Parameters
        ----------
        traces : TraceSet
        """
        if self._pending is not None:
            self.dropped += 1
        self._pending = traces

    def clear(self) -> None:
        """Discard anything pending and reset the display.

        Subclasses extend this; the base only forgets the pending trace.
        """
        self._pending = None

    # -- painting ----------------------------------------------------------

    def draw(self, traces: TraceSet) -> None:
        """Render one trace set. Implemented by each view."""
        raise NotImplementedError

    def _repaint(self) -> None:
        traces, self._pending = self._pending, None
        if traces is None:
            return
        self.draw(traces)
        self.painted += 1
        self.framePainted.emit()
