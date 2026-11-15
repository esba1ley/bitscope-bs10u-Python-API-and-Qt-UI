"""Small controls shared by more than one view."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QCheckBox,
    QDoubleSpinBox,
    QHBoxLayout,
    QLabel,
    QSpinBox,
    QWidget,
)

from bitscope.gui.views.persistence import DEFAULT_DEPTH, DEFAULT_HALF_LIFE, MAXIMUM_DEPTH

__all__ = [
    "MAXIMUM_HZ",
    "MINIMUM_HZ",
    "CursorControls",
    "FrequencyRange",
    "PersistenceControls",
]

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


class PersistenceControls(QWidget):
    """Enable persistence, and say how deep and how fast it fades.

    A control that cannot do anything is disabled rather than left live: the
    depth and the fade are meaningless with persistence off, and the half-life
    is meaningless with fade off.

    Parameters
    ----------
    parent : QWidget, optional

    Attributes
    ----------
    changed : Signal
        Emitted whenever any of the four controls moves.
    """

    changed = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)

        self.persist = QCheckBox("Persist")
        self.persist.setToolTip(
            "Overlay recent frames behind the live trace, so jitter, drift and "
            "an occasional glitch become visible"
        )

        self.depth = QSpinBox()
        self.depth.setRange(1, MAXIMUM_DEPTH)
        self.depth.setValue(DEFAULT_DEPTH)
        self.depth.setSuffix(" deep")
        self.depth.setToolTip("How many past frames to keep")

        self.fade = QCheckBox("Fade")
        self.fade.setToolTip("Dim older frames, so the newest stands out from the trail")

        self.half_life = QDoubleSpinBox()
        self.half_life.setRange(1.0, 100.0)
        self.half_life.setDecimals(1)
        self.half_life.setValue(DEFAULT_HALF_LIFE)
        self.half_life.setSuffix(" cap")
        self.half_life.setToolTip("Captures over which a frame halves in brightness")

        for widget in (self.persist, self.fade):
            widget.toggled.connect(self._on_changed)
        for box in (self.depth, self.half_life):
            box.valueChanged.connect(self._on_changed)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        for widget in (self.persist, self.depth, self.fade, self.half_life):
            layout.addWidget(widget)

        self._apply_sensitivity()

    # -- state -------------------------------------------------------------

    @property
    def enabled(self) -> bool:
        """Whether persistence is switched on."""
        return self.persist.isChecked()

    @property
    def depth_frames(self) -> int:
        """Frames of history to keep."""
        return self.depth.value()

    @property
    def fade_enabled(self) -> bool:
        """Whether older frames dim."""
        return self.fade.isChecked()

    @property
    def half_life_captures(self) -> float:
        """Captures over which a frame halves in brightness."""
        return self.half_life.value()

    # -- internals ---------------------------------------------------------

    def _apply_sensitivity(self) -> None:
        self.depth.setEnabled(self.enabled)
        self.fade.setEnabled(self.enabled)
        self.half_life.setEnabled(self.enabled and self.fade_enabled)

    def _on_changed(self) -> None:
        self._apply_sensitivity()
        self.changed.emit()


class CursorControls(QWidget):
    """Show or hide each axis's cursor pair, and display the readout.

    Parameters
    ----------
    parent : QWidget, optional

    Attributes
    ----------
    changed : Signal
        Emitted when either pair is shown or hidden.
    """

    changed = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)

        self.x_cursors = QCheckBox("X")
        self.x_cursors.setToolTip("Two draggable vertical cursors, with their separation")
        self.y_cursors = QCheckBox("Y")
        self.y_cursors.setToolTip("Two draggable horizontal cursors, with their separation")
        for box in (self.x_cursors, self.y_cursors):
            box.toggled.connect(self.changed)

        #: Carries both the cursor readout and the hover readout.
        self.readout = QLabel("")

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(QLabel("Cursors"))
        layout.addWidget(self.x_cursors)
        layout.addWidget(self.y_cursors)
        layout.addWidget(self.readout, 1)

    # -- state -------------------------------------------------------------

    @property
    def x_enabled(self) -> bool:
        """Whether the vertical pair is shown."""
        return self.x_cursors.isChecked()

    @property
    def y_enabled(self) -> bool:
        """Whether the horizontal pair is shown."""
        return self.y_cursors.isChecked()

    def show_readout(self, text: str) -> None:
        """Display *text*, or clear the readout if it is empty."""
        self.readout.setText(text)
