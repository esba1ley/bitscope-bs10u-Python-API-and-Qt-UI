"""The frequency-domain display: a single FFT or a Welch PSD.

Both come from :mod:`bitscope.analysis`, which is pure numpy and free of Qt, so
everything interesting here is testable without a widget. This module is the
thin part: pick a channel, pick a method, draw the result.

The two methods answer different questions and the view offers both rather than
choosing. A single FFT resolves every harmonic but its noise floor swings tens
of dB between adjacent bins; Welch averages that into a floor a number can be
read off, and pays for it in resolution. See :doc:`/analysis`.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox, QComboBox, QHBoxLayout, QLabel, QWidget

from bitscope.analysis import estimate_frequency, psd, spectrum
from bitscope.gui.views.axes import DecadeLogAxis
from bitscope.gui.views.base import CHANNEL_COLOURS, DEFAULT_REFRESH_HZ, ThrottledView
from bitscope.gui.views.controls import FrequencyRange

if TYPE_CHECKING:
    from bitscope.scope import TraceSet

#: Welch segment length, in samples. Long enough to resolve a low-frequency
#: tone, short enough that a typical capture yields several segments to average.
PSD_SEGMENT = 1024

#: Lowest level drawn, in dB relative to the peak. Below this is the noise
#: floor's noise floor, and plotting it only compresses everything else.
FLOOR_DB = -100.0


class SpectrumView(ThrottledView):
    """Amplitude spectrum or power spectral density of one channel.

    Parameters
    ----------
    refresh_hz : float
        Repaint rate.
    parent : QWidget, optional
    """

    def __init__(self, refresh_hz: float = DEFAULT_REFRESH_HZ, parent: QWidget | None = None):
        super().__init__(refresh_hz, parent)

        self.channel = QComboBox()
        self.channel.addItems(["A", "B"])
        self.method = QComboBox()
        self.method.addItems(["FFT", "Welch PSD"])
        self.logarithmic = QCheckBox("Log frequency")
        self.logarithmic.setChecked(True)
        self.logarithmic.toggled.connect(self._apply_scale)
        self.frequency_range = FrequencyRange()
        self.frequency_range.changed.connect(self._apply_range)
        #: Reads the dominant frequency off the displayed spectrum.
        self.peak = QLabel("--")

        controls = QHBoxLayout()
        controls.addWidget(QLabel("Channel"))
        controls.addWidget(self.channel)
        controls.addWidget(QLabel("Method"))
        controls.addWidget(self.method)
        controls.addWidget(self.logarithmic)
        controls.addWidget(QLabel("Range"))
        controls.addWidget(self.frequency_range)
        controls.addStretch(1)
        controls.addWidget(QLabel("Peak"))
        controls.addWidget(self.peak)
        bar = QWidget()
        bar.setLayout(controls)

        self.plot = pg.PlotWidget(axisItems={"bottom": DecadeLogAxis(orientation="bottom")})
        self.plot.setBackground(None)
        self.plot.showGrid(x=True, y=True, alpha=0.3)
        self.plot.setLabel("left", "dB relative to peak")
        # No `units=` on the frequency axis, and no SI prefix. In log mode
        # pyqtgraph transforms the data to log10 and the axis then shows
        # exponents; applying an SI prefix to an exponent produced ticks
        # reading 10^-227 and a label of "frequency (e27Hz)". The unit goes in
        # the label text instead, where it cannot be scaled.
        self.plot.setLabel("bottom", "frequency (Hz)")
        self.plot.getPlotItem().getAxis("bottom").enableAutoSIPrefix(False)
        self.plot.setYRange(FLOOR_DB, 5)
        self._curve = self.plot.plot(pen=pg.mkPen(CHANNEL_COLOURS["A"], width=1))
        self._marker = pg.InfiniteLine(
            pos=0.0, angle=90, pen=pg.mkPen("#d62728", width=1, style=Qt.PenStyle.DashLine)
        )
        self._marker.setVisible(False)
        self.plot.addItem(self._marker)
        #: The frequency the marker points at, in hertz, independent of
        #: whichever scale the axis happens to be using.
        self._dominant_hz: float | None = None
        self._apply_scale()

        self._layout.addWidget(bar)
        self._layout.addWidget(self.plot, 1)

    # -- state -------------------------------------------------------------

    @property
    def uses_welch(self) -> bool:
        """Whether the Welch PSD is selected rather than a single FFT."""
        return self.method.currentIndex() == 1

    def clear(self) -> None:
        """Blank the curve and discard anything pending."""
        super().clear()
        self._curve.setData([], [])
        self._dominant_hz = None
        self._place_marker()
        self.peak.setText("--")

    def draw(self, traces: TraceSet) -> None:
        """Transform the selected channel and plot it."""
        name = self.channel.currentText()
        if name not in traces.channels:
            # Asking for a channel that is not being captured is a normal
            # state, not an error: the user can select B before enabling it.
            self._curve.setData([], [])
            self._dominant_hz = None
            self._place_marker()
            self.peak.setText(f"CH{name} not captured")
            return

        trace = traces[name]
        # Only the evenly sampled part may be transformed: a shot-mode record is
        # acquired at two rates, so an FFT across the whole of one is meaningless
        # (JOURNAL C-30).
        volts, rate = trace.uniform_span()
        if self.uses_welch:
            frequencies, levels = psd(volts, rate, segment=PSD_SEGMENT)
        else:
            frequencies, levels = spectrum(volts, rate)

        # Drop bin zero. The transform already removes the mean, so DC is no
        # longer the towering spike it would otherwise be -- but zero hertz
        # still has nowhere to go on a logarithmic axis.
        frequencies, levels = frequencies[1:], levels[1:]
        self._curve.setPen(pg.mkPen(CHANNEL_COLOURS.get(name, "#888888"), width=1))
        self._curve.setData(frequencies, np.maximum(levels, FLOOR_DB))
        self.frequency_range.limit(float(frequencies[-1]))
        self._apply_range()

        self._dominant_hz = estimate_frequency(volts, rate) or None
        self._place_marker()
        self.peak.setText(f"{self._dominant_hz:,.1f} Hz" if self._dominant_hz else "--")

    # -- internals ---------------------------------------------------------

    def _place_marker(self) -> None:
        """Put the peak marker where the *axis* expects it.

        In log mode pyqtgraph works in log10 of the data, so a marker given a
        raw frequency lands far outside the plot --- 1000 on an axis running
        from 2 to 5. The frequency is therefore kept in hertz and converted
        here, which also means toggling the scale moves the marker correctly.
        """
        if not self._dominant_hz or self._dominant_hz <= 0:
            self._marker.setVisible(False)
            return
        position = self._dominant_hz
        if self.logarithmic.isChecked():
            position = float(np.log10(position))
        self._marker.setPos(position)
        self._marker.setVisible(True)

    def _apply_range(self) -> None:
        """Bound the frequency axis, in whichever coordinates the axis uses."""
        low, high = self.frequency_range.range_hz
        if self.logarithmic.isChecked():
            low, high = float(np.log10(low)), float(np.log10(high))
        self.plot.setXRange(low, high, padding=0)

    def _apply_scale(self) -> None:
        self.plot.setLogMode(x=self.logarithmic.isChecked(), y=False)
        self._place_marker()
        self._apply_range()
