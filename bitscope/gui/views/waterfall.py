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
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QPushButton, QSpinBox, QWidget

from bitscope.analysis import WaterfallBuffer, spectrum
from bitscope.gui.views.base import DEFAULT_REFRESH_HZ, ThrottledView

if TYPE_CHECKING:
    from bitscope.scope import TraceSet

#: How many captures of history to keep by default.
DEFAULT_DEPTH = 200

#: Displayed dynamic range, in dB relative to each capture's own peak.
LEVEL_RANGE_DB = (-90.0, 0.0)

#: Frequency spans offered, as ``(label, hertz)``. A tone at a few kilohertz
#: in a 300 kHz Nyquist occupies one pixel column, so a full-span waterfall is
#: usually the least useful view of it. ``None`` means the whole band.
SPANS: tuple[tuple[str, float | None], ...] = (
    ("Full", None),
    ("100 kHz", 100e3),
    ("50 kHz", 50e3),
    ("20 kHz", 20e3),
    ("10 kHz", 10e3),
    ("5 kHz", 5e3),
    ("2 kHz", 2e3),
    ("1 kHz", 1e3),
)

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
        self._nyquist_hz: float | None = None

        self.channel = QComboBox()
        self.channel.addItems(["A", "B"])
        self.channel.currentIndexChanged.connect(self.clear)
        self.depth = QSpinBox()
        self.depth.setRange(20, 2000)
        self.depth.setSingleStep(20)
        self.depth.setValue(DEFAULT_DEPTH)
        self.depth.setSuffix(" rows")
        self.depth.valueChanged.connect(self.clear)
        self.span = QComboBox()
        for label, _hz in SPANS:
            self.span.addItem(label)
        self.span.setCurrentIndex(4)  # 10 kHz: the audio band and a bit over
        self.span.currentIndexChanged.connect(self._apply_span)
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
        controls.addWidget(QLabel("Span"))
        controls.addWidget(self.span)
        controls.addWidget(QLabel("Detail"))
        controls.addWidget(self.detail)
        controls.addWidget(QLabel("Colours"))
        controls.addWidget(self.colour_map)
        controls.addStretch(1)
        controls.addWidget(self.reset)
        bar = QWidget()
        bar.setLayout(controls)

        self.plot = pg.PlotWidget()
        self.plot.setBackground(None)
        self.plot.setLabel("bottom", "frequency", units="Hz")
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
        self._nyquist_hz = None
        self.image.clear()

    def draw(self, traces: TraceSet) -> None:
        """Append one capture's spectrum as the newest row."""
        name = self.channel.currentText()
        if name not in traces.channels:
            return

        trace = traces[name]
        frequencies, levels = spectrum(
            trace.volts, trace.sample_rate_hz, pad=DETAILS[self.detail.currentIndex()]
        )
        levels = levels[1:]  # drop bin zero, as the spectrum view does

        # A change in sample count or rate changes the frequency axis, so the
        # rows already stored describe different frequencies. Start over rather
        # than stack incomparable rows.
        if self._buffer is None or self._buffer.bins != len(levels):
            self._buffer = WaterfallBuffer(depth=self.depth.value(), bins=len(levels))
        self._nyquist_hz = float(frequencies[-1])
        self._buffer.add(np.clip(levels, *LEVEL_RANGE_DB))

        # The buffer is always `depth` rows with the newest last and unfilled
        # rows as -inf at the top. Flip it so the newest is row zero, which is
        # what "captures ago" counts from, and substitute the floor for -inf so
        # the empty part renders as background rather than as a special value.
        image = np.flipud(self._buffer.image)
        image = np.nan_to_num(image, neginf=LEVEL_RANGE_DB[0])
        self.image.setImage(image.T, autoLevels=False, levels=LEVEL_RANGE_DB)
        # Map image pixels onto real axes: frequency across, history down. The
        # rectangle spans the whole buffer, not just the filled part; the view
        # range below is what hides the rest.
        self.image.setRect(pg.QtCore.QRectF(0.0, 0.0, self._nyquist_hz, float(image.shape[0])))
        self._apply_span()
        self.plot.setYRange(0.0, float(max(self._buffer.rows, 1)), padding=0)

    # -- internals ---------------------------------------------------------

    def _apply_span(self) -> None:
        """Show only the low end of the band, where the signal usually is."""
        if self._nyquist_hz is None:
            return
        wanted = SPANS[self.span.currentIndex()][1]
        top = self._nyquist_hz if wanted is None else min(wanted, self._nyquist_hz)
        self.plot.setXRange(0.0, top, padding=0)

    def _apply_colour_map(self) -> None:
        self.image.setColorMap(pg.colormap.get(self.colour_map.currentText()))
