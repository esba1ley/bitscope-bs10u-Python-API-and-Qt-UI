"""A rolling spectrogram: spectra stacked over time.

One row per capture, newest at the top, colour is magnitude in dB. It shows
what a single spectrum cannot --- whether a peak is steady, drifting or
intermittent --- which is the whole reason for keeping history rather than
redrawing one spectrum faster.

The accumulation is :class:`~bitscope.analysis.WaterfallBuffer`, which is pure
numpy and refuses a row of the wrong length rather than stretching it: a
silently misaligned frequency axis would make every row above the change a lie.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np
import pyqtgraph as pg
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QWidget,
)

from bitscope.analysis import WaterfallBuffer, log_resample, spectrum
from bitscope.gui.views.axes import DecadeLogAxis
from bitscope.gui.views.base import DEFAULT_REFRESH_HZ, ThrottledView
from bitscope.gui.views.controls import FrequencyRange

if TYPE_CHECKING:
    from bitscope.scope import TraceSet

#: How many captures of history to keep by default.
DEFAULT_DEPTH = 200

#: Displayed dynamic range, in dB relative to each capture's own peak.
LEVEL_RANGE_DB = (-90.0, 0.0)

#: Columns across the image when the frequency axis is logarithmic. The FFT's
#: own bins are evenly spaced in frequency, so a log axis needs them resampled
#: onto a log grid --- drawing linear columns against a log axis places every
#: one of them wrongly. See :func:`~bitscope.analysis.log_resample`.
LOG_COLUMNS = 700

#: Zero-padding factors offered as "Detail". Padding interpolates between
#: bins; it does not add resolution, which is fixed at 1/duration by the
#: capture window. At a 5 ms window a 10 kHz span holds only 50 real bins, so
#: without this the image is visibly blocky.
DETAILS = (1, 2, 4, 8)

#: Colour maps offered. ``inferno`` and ``magma`` are perceptually uniform, so
#: equal steps in level look like equal steps in brightness --- which a
#: rainbow map emphatically does not deliver.
COLOUR_MAPS = ("inferno", "magma", "viridis", "plasma", "cividis")


class WaterfallView(ThrottledView):
    """Spectra stacked over time, as a scrolling image.

    Parameters
    ----------
    refresh_hz : float
        Repaint rate.
    parent : QWidget, optional
    """

    def __init__(self, refresh_hz: float = DEFAULT_REFRESH_HZ, parent: QWidget | None = None):
        super().__init__(refresh_hz, parent)

        self._buffer: WaterfallBuffer | None = None
        self._extent: tuple[float, float] = (0.0, 1.0)

        self.channel = QComboBox()
        self.channel.addItems(["A", "B"])
        self.channel.currentIndexChanged.connect(self.clear)
        self.depth = QSpinBox()
        self.depth.setRange(20, 2000)
        self.depth.setSingleStep(20)
        self.depth.setValue(DEFAULT_DEPTH)
        self.depth.setSuffix(" rows")
        self.depth.valueChanged.connect(self.clear)
        self.logarithmic = QCheckBox("Log")
        self.logarithmic.setChecked(True)
        self.logarithmic.toggled.connect(self._on_scale_changed)
        self.frequency_range = FrequencyRange()
        self.frequency_range.changed.connect(self.clear)
        self.detail = QComboBox()
        for factor in DETAILS:
            self.detail.addItem(f"{factor}x")
        self.detail.setCurrentIndex(2)  # 4x: smooth without being slow
        self.detail.setToolTip(
            "Interpolate between frequency bins. Real resolution comes from a "
            "longer capture window, not from this."
        )
        self.detail.currentIndexChanged.connect(self.clear)
        self.colour_map = QComboBox()
        self.colour_map.addItems(COLOUR_MAPS)
        self.colour_map.currentTextChanged.connect(self._apply_colour_map)
        self.reset = QPushButton("Clear")
        self.reset.clicked.connect(self.clear)

        controls = QHBoxLayout()
        controls.addWidget(QLabel("Channel"))
        controls.addWidget(self.channel)
        controls.addWidget(QLabel("Depth"))
        controls.addWidget(self.depth)
        controls.addWidget(self.logarithmic)
        controls.addWidget(QLabel("Range"))
        controls.addWidget(self.frequency_range)
        controls.addWidget(QLabel("Detail"))
        controls.addWidget(self.detail)
        controls.addWidget(QLabel("Colours"))
        controls.addWidget(self.colour_map)
        controls.addStretch(1)
        controls.addWidget(self.reset)
        bar = QWidget()
        bar.setLayout(controls)

        # A DecadeLogAxis rather than pyqtgraph's log mode: the columns are
        # resampled onto a log grid here, so the view's own coordinates are
        # already log10 of frequency and must not be transformed again.
        self.plot = pg.PlotWidget(axisItems={"bottom": DecadeLogAxis(orientation="bottom")})
        self.plot.setBackground(None)
        self.plot.setLabel("bottom", "frequency (Hz)")
        self.plot.setLabel("left", "captures ago")
        self.plot.invertY(True)
        self.image = pg.ImageItem()
        self.plot.addItem(self.image)
        self._apply_colour_map()

        self._layout.addWidget(bar)
        self._layout.addWidget(self.plot, 1)

    # -- state -------------------------------------------------------------

    @property
    def rows(self) -> int:
        """How many spectra are currently stacked."""
        return 0 if self._buffer is None else self._buffer.rows

    def clear(self) -> None:
        """Throw the history away and start accumulating again.

        Also called whenever the channel or depth changes, because a buffer
        holding rows from two different sources is not a picture of anything.
        """
        super().clear()
        self._buffer = None
        self.image.clear()

    def draw(self, traces: TraceSet) -> None:
        """Append one capture's spectrum as the newest row."""
        name = self.channel.currentText()
        if name not in traces.channels:
            return

        trace = traces[name]
        # Only the evenly sampled part may be transformed (JOURNAL C-30).
        volts, rate = trace.uniform_span()
        frequencies, levels = spectrum(volts, rate, pad=DETAILS[self.detail.currentIndex()])
        frequencies, levels = frequencies[1:], levels[1:]  # drop bin zero
        nyquist = float(frequencies[-1])
        self.frequency_range.limit(nyquist)
        low, high = self.frequency_range.range_hz
        high = min(high, nyquist)
        if high <= low:
            return

        if self.logarithmic.isChecked():
            # Resample onto log-spaced columns. Peak-hold where the grid is
            # coarser than the bins, so a narrow line is not averaged away.
            _grid, row = log_resample(frequencies, levels, low, high, columns=LOG_COLUMNS)
            self._extent = (float(np.log10(low)), float(np.log10(high)))
        else:
            inside = (frequencies >= low) & (frequencies <= high)
            row = levels[inside]
            self._extent = (low, high)
        if row.size == 0:
            return

        # Any change in the grid's length means the stored rows describe
        # different frequencies, so start over rather than stack incomparable
        # rows.
        if self._buffer is None or self._buffer.bins != len(row):
            self._buffer = WaterfallBuffer(depth=self.depth.value(), bins=len(row))
        self._buffer.add(np.clip(row, *LEVEL_RANGE_DB))

        # The buffer is always `depth` rows with the newest last and unfilled
        # rows as -inf at the top. Flip it so the newest is row zero, which is
        # what "captures ago" counts from, and substitute the floor for -inf so
        # the empty part renders as background rather than as a special value.
        image = np.flipud(self._buffer.image)
        image = np.nan_to_num(image, neginf=LEVEL_RANGE_DB[0])
        self.image.setImage(image.T, autoLevels=False, levels=LEVEL_RANGE_DB)
        left, right = self._extent
        self.image.setRect(pg.QtCore.QRectF(left, 0.0, right - left, float(image.shape[0])))
        self.plot.setXRange(left, right, padding=0)
        self.plot.setYRange(0.0, float(max(self._buffer.rows, 1)), padding=0)

    # -- internals ---------------------------------------------------------

    def _on_scale_changed(self) -> None:
        """Switching between log and linear changes the grid, so start over."""
        self.plot.getPlotItem().getAxis("bottom").set_logarithmic(self.logarithmic.isChecked())
        self.clear()

    def _apply_colour_map(self) -> None:
        self.image.setColorMap(pg.colormap.get(self.colour_map.currentText()))
