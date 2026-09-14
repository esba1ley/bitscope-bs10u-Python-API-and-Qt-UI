"""Small controls shared by more than one view."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QAbstractSpinBox, QDoubleSpinBox, QHBoxLayout, QLabel, QWidget

__all__ = ["MAXIMUM_HZ", "MINIMUM_HZ", "FrequencyRange"]

#: Lowest selectable frequency. One hertz rather than zero, because these
#: ranges are used on logarithmic axes where zero has nowhere to go.
MINIMUM_HZ = 1.0

#: Highest selectable frequency. Above any Nyquist this instrument can reach,
#: so the control never becomes the binding limit; :meth:`FrequencyRange.limit`
#: brings it down to what the data actually covers.
MAXIMUM_HZ = 10_000_000.0


class FrequencyRange(QWidget):
    """A low/high frequency pair, for bounding a display's x-axis.

    Parameters
    ----------
    low_hz, high_hz : float
        Initial range.
    parent : QWidget, optional

    Attributes
    ----------
    changed : Signal
        Emitted whenever either end moves.
    """

    changed = Signal()

    def __init__(
        self, low_hz: float = 20.0, high_hz: float = 20_000.0, parent: QWidget | None = None
    ):
        super().__init__(parent)
        self.low = QDoubleSpinBox()
        self.high = QDoubleSpinBox()
        for box, value in ((self.low, low_hz), (self.high, high_hz)):
            box.setDecimals(0)
            box.setRange(MINIMUM_HZ, MAXIMUM_HZ)
            box.setSuffix(" Hz")
            box.setMinimumWidth(96)
            # Steps that scale with the value. A fixed step is unusable on a
            # control that spans five decades: single-stepping from 20 Hz to
            # 20 kHz in 1 Hz increments is not a control, it is an endurance
            # test.
            box.setStepType(QAbstractSpinBox.StepType.AdaptiveDecimalStepType)
            box.setValue(value)
            box.valueChanged.connect(self._on_changed)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.low)
        layout.addWidget(QLabel("to"))
        layout.addWidget(self.high)

    @property
    def range_hz(self) -> tuple[float, float]:
        """The selected range, as ``(low, high)``."""
        return self.low.value(), self.high.value()

    def limit(self, highest_hz: float) -> None:
        """Clamp the control to what the data covers, without announcing it.

        Called when the sample rate changes, so the user cannot ask for a band
        the capture does not contain. Silent because it is bookkeeping: the
        caller is already redrawing.

        Parameters
        ----------
        highest_hz : float
            Nyquist for the current capture.
        """
        top = max(min(highest_hz, MAXIMUM_HZ), MINIMUM_HZ * 2)
        for box in (self.low, self.high):
            blocked = box.blockSignals(True)
            box.setMaximum(top if box is self.high else max(top - 1, MINIMUM_HZ))
            box.blockSignals(blocked)

    def _on_changed(self) -> None:
        # Keep the range non-degenerate. An inverted or empty one is not a
        # view, and on a log axis it is a division by zero waiting to happen.
        if self.high.value() <= self.low.value():
            if self.sender() is self.low:
                self.high.setValue(min(self.low.value() * 2, self.high.maximum()))
            else:
                self.low.setValue(max(self.high.value() / 2, self.low.minimum()))
        self.changed.emit()
