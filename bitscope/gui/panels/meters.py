"""Numeric readouts derived from the displayed trace.

Separate from the plot because numbers and pictures answer different questions:
a plot shows shape, a meter answers "how big" without the user measuring it off
a grid.

Updated on a slower timer than the plot. Frequency estimation costs an FFT per
channel, and there is nothing to be gained by recomputing a four-digit readout
thirty times a second --- it would only be unreadable.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QGridLayout, QGroupBox, QLabel

from bitscope.analysis import estimate_frequency

if TYPE_CHECKING:
    from bitscope.scope import TraceSet

#: Readout refresh, in hertz. Slow enough to read, and slow enough that the
#: per-channel FFT does not compete with the plot for the GUI thread.
DEFAULT_REFRESH_HZ = 5.0

#: Column headings, in order.
COLUMNS = ("Channel", "Vpp", "Mean", "RMS", "Frequency")

#: A channel whose peak-to-peak is below this fraction of the selected window
#: is treated as carrying no signal, and its frequency reads "--". Estimating
#: a frequency from noise always succeeds --- the FFT has a largest bin either
#: way --- and a grounded channel confidently reporting 1,950.6 Hz is worse
#: than no reading, because it looks like a measurement.
MINIMUM_SIGNAL_FRACTION = 0.01


class MeterPanel(QGroupBox):
    """Peak-to-peak, mean, RMS and frequency, per channel.

    Parameters
    ----------
    refresh_hz : float
        How often to recompute the readouts.
    parent : QWidget, optional
    """

    def __init__(self, refresh_hz: float = DEFAULT_REFRESH_HZ, parent=None):
        super().__init__("Measurements", parent)
        if refresh_hz <= 0:
            raise ValueError(f"refresh_hz must be positive, got {refresh_hz}")

        self._pending: TraceSet | None = None
        self._rows: dict[str, tuple[QLabel, ...]] = {}
        #: How many times the readouts have been recomputed.
        self.updates = 0

        self._layout = QGridLayout(self)
        for column, heading in enumerate(COLUMNS):
            label = QLabel(heading)
            label.setStyleSheet("font-weight: bold;")
            self._layout.addWidget(label, 0, column)

        self._timer = QTimer(self)
        self._timer.setInterval(int(1000 / refresh_hz))
        self._timer.timeout.connect(self._recompute)
        self._timer.start()

    def show_traces(self, traces: TraceSet) -> None:
        """Accept a trace set; the readouts update on the next tick."""
        self._pending = traces

    def clear(self) -> None:
        """Remove every row and discard anything pending."""
        self._pending = None
        for widgets in self._rows.values():
            for widget in widgets:
                self._layout.removeWidget(widget)
                widget.deleteLater()
        self._rows.clear()

    def reading(self, channel: str) -> tuple[str, ...]:
        """Return the displayed text for one channel, for tests and diagnostics.

        Parameters
        ----------
        channel : str

        Returns
        -------
        tuple of str
            The row's cells, including the channel name.
        """
        return tuple(label.text() for label in self._rows[channel])

    # -- internals ---------------------------------------------------------

    def _recompute(self) -> None:
        traces, self._pending = self._pending, None
        if traces is None:
            return

        for name in list(self._rows):
            if name not in traces.channels:
                for widget in self._rows.pop(name):
                    self._layout.removeWidget(widget)
                    widget.deleteLater()

        for name in traces.channels:
            trace = traces[name]
            bottom, top = trace.window_v
            carries_signal = trace.peak_to_peak_v >= (top - bottom) * MINIMUM_SIGNAL_FRACTION
            # Only the evenly sampled part may be transformed: a shot-mode
            # record is acquired at two rates (JOURNAL C-30).
            span, span_rate = trace.uniform_span()
            frequency = estimate_frequency(span, span_rate) if carries_signal else 0.0
            self._set_row(
                name,
                (
                    f"CH{name}",
                    f"{trace.peak_to_peak_v:.3f} V",
                    f"{trace.mean_v:.3f} V",
                    f"{trace.rms_v:.3f} V",
                    f"{frequency:,.1f} Hz" if frequency else "--",
                ),
            )
        self.updates += 1

    def _set_row(self, channel: str, values: tuple[str, ...]) -> None:
        widgets = self._rows.get(channel)
        if widgets is None:
            widgets = tuple(QLabel() for _ in COLUMNS)
            row = len(self._rows) + 1
            for column, widget in enumerate(widgets):
                self._layout.addWidget(widget, row, column)
            self._rows[channel] = widgets
        for widget, text in zip(widgets, values, strict=True):
            widget.setText(text)
