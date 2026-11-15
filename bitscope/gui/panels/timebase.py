"""Timebase: how long a capture covers, and how finely it is sampled."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QComboBox, QFormLayout, QGroupBox, QSpinBox

if TYPE_CHECKING:
    from bitscope.gui.acquisition import AcquisitionSettings

#: Selectable capture windows, as ``(label, seconds)``. A list rather than a
#: free-entry box because a scope's timebase is a knob with detents, and
#: because arbitrary values invite windows the device cannot actually plan.
DURATIONS: tuple[tuple[str, float], ...] = (
    ("20 us", 20e-6),
    ("50 us", 50e-6),
    ("100 us", 100e-6),
    ("200 us", 200e-6),
    ("500 us", 500e-6),
    ("1 ms", 1e-3),
    ("2 ms", 2e-3),
    ("5 ms", 5e-3),
    ("10 ms", 10e-3),
    ("20 ms", 20e-3),
    ("50 ms", 50e-3),
    ("100 ms", 100e-3),
)

#: Index of the entry selected before anything is chosen.
DEFAULT_DURATION_INDEX = 5


class TimebasePanel(QGroupBox):
    """Capture window and sample count.

    Parameters
    ----------
    parent : QWidget, optional

    Attributes
    ----------
    changed : Signal
        Emitted when either control moves.
    """

    changed = Signal()

    def __init__(self, parent=None):
        super().__init__("Timebase", parent)

        self.duration = QComboBox()
        for label, _seconds in DURATIONS:
            self.duration.addItem(label)
        self.duration.setCurrentIndex(DEFAULT_DURATION_INDEX)
        self.duration.currentIndexChanged.connect(self.changed)

        self.samples = QSpinBox()
        # The device returns at most what its buffer holds; asking for more is
        # not an error, it just quietly returns fewer, so the ceiling here is
        # generous rather than a claim about the hardware.
        self.samples.setRange(50, 12000)
        self.samples.setSingleStep(100)
        self.samples.setValue(1000)
        self.samples.valueChanged.connect(self.changed)

        layout = QFormLayout(self)
        layout.addRow("Window", self.duration)
        layout.addRow("Samples", self.samples)

    @property
    def duration_s(self) -> float:
        """The selected capture window, in seconds."""
        return DURATIONS[self.duration.currentIndex()][1]

    def apply_to(self, settings: AcquisitionSettings) -> AcquisitionSettings:
        """Return *settings* with this panel's timebase applied."""
        return settings.replace(duration_s=self.duration_s, samples=self.samples.value())
