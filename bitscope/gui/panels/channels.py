"""Which channels to capture, and the input window they are measured against."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
)

if TYPE_CHECKING:
    from bitscope.gui.acquisition import AcquisitionSettings, InstrumentInfo


class ChannelPanel(QGroupBox):
    """Channel enables plus the input voltage window.

    The window bounds come from the instrument, which the GUI thread cannot
    interrogate, so they arrive through
    :class:`~bitscope.gui.acquisition.InstrumentInfo` and are applied by
    :meth:`set_limits`. Until then the spin boxes hold conservative defaults.

    Parameters
    ----------
    parent : QWidget, optional

    Attributes
    ----------
    changed : Signal
        Emitted when a channel is toggled or the window altered.
    """

    changed = Signal()

    def __init__(self, parent=None):
        super().__init__("Channels", parent)

        self.channel_a = QCheckBox("A")
        self.channel_a.setChecked(True)
        self.channel_b = QCheckBox("B")
        for box in (self.channel_a, self.channel_b):
            box.toggled.connect(self._on_channel_toggled)

        enables = QHBoxLayout()
        enables.addWidget(self.channel_a)
        enables.addWidget(self.channel_b)
        enables.addStretch(1)

        self.low_v = QDoubleSpinBox()
        self.high_v = QDoubleSpinBox()
        for box in (self.low_v, self.high_v):
            box.setDecimals(2)
            box.setSingleStep(0.25)
            box.setSuffix(" V")
            box.setRange(-100.0, 100.0)
            # Wide enough for a negative two-decimal value plus the suffix and
            # the spin arrows; the default clips "-0.50 V" to "-0.!".
            box.setMinimumWidth(88)
        self.low_v.setValue(-1.0)
        self.high_v.setValue(4.5)
        self.low_v.valueChanged.connect(self._on_window_changed)
        self.high_v.valueChanged.connect(self._on_window_changed)

        self.widest = QPushButton("Widest")
        self.widest.setToolTip("Select the largest window the device can reach")
        self.widest.clicked.connect(self.select_widest)

        window = QHBoxLayout()
        window.addWidget(self.low_v)
        window.addWidget(QLabel("to"))
        window.addWidget(self.high_v)
        window.addWidget(self.widest)

        layout = QFormLayout(self)
        layout.addRow("Capture", enables)
        layout.addRow("Window", window)

        self._limits: tuple[float, float] | None = None

    # -- instrument-supplied bounds ----------------------------------------

    def set_limits(self, info: InstrumentInfo) -> None:
        """Bound the window controls by what the device can actually select.

        The bounds are rounded **inwards** to the spin boxes' own precision.
        A spin box showing two decimals rounds its range to the nearest
        hundredth, so the true limit 9.9555 V would become a selectable
        9.96 V --- which the device cannot reach, and which
        :meth:`~bitscope.calibrate.ConverterCalibration.settings_for` rightly
        rejects. The capture then fails and the run stops, over a value the UI
        itself offered. Rounding a displayed limit must never widen it.

        This bounds the window; it does **not** choose one. Selecting the
        widest window here --- which this did until 2026-09-28 --- silently
        opted every fresh session into the least accurate setting the device
        has, because the widest window's bottom lies in the converter's
        saturation knee. ``setRange`` still pulls a value that is now out of
        reach back inside, which is the only adjustment connecting justifies.
        :meth:`select_widest`, behind the **Widest** button, remains the way to
        ask for maximum headroom; D-0024 records why it is not the default.

        Parameters
        ----------
        info : ~bitscope.gui.acquisition.InstrumentInfo
        """
        decimals = self.low_v.decimals()
        step = 10.0**-decimals
        low, high = info.widest_window_v
        # Round to the displayed precision, then step back inside if that
        # landed outside. Dividing by the step and taking a floor or ceiling
        # instead is not safe: -5.22 / 0.01 is -521.9999999999999 in binary,
        # so the ceiling moves the limit by a whole cent for no reason.
        low = round(low, decimals)
        if low < info.widest_window_v[0]:
            low = round(low + step, decimals)
        high = round(high, decimals)
        if high > info.widest_window_v[1]:
            high = round(high - step, decimals)
        self._limits = (low, high)
        for box in (self.low_v, self.high_v):
            box.setRange(low, high)

    def select_widest(self) -> None:
        """Set the window to the widest the device can reach."""
        if self._limits is None:
            return
        low, high = self._limits
        blocked = [box.blockSignals(True) for box in (self.low_v, self.high_v)]
        self.low_v.setValue(low)
        self.high_v.setValue(high)
        for box, was in zip((self.low_v, self.high_v), blocked, strict=True):
            box.blockSignals(was)
        self.changed.emit()

    # -- state -------------------------------------------------------------

    @property
    def channels(self) -> tuple[str, ...]:
        """The enabled channels, in order."""
        names = []
        if self.channel_a.isChecked():
            names.append("A")
        if self.channel_b.isChecked():
            names.append("B")
        return tuple(names)

    @property
    def window_v(self) -> tuple[float, float]:
        """The selected input window."""
        return self.low_v.value(), self.high_v.value()

    def apply_to(self, settings: AcquisitionSettings) -> AcquisitionSettings:
        """Return *settings* with the channels and window applied."""
        return settings.replace(channels=self.channels, volts=self.window_v)

    # -- internals ---------------------------------------------------------

    def _on_channel_toggled(self) -> None:
        # Refuse to turn off the last channel rather than sending the worker a
        # capture with nothing in it, which the driver would reject anyway --
        # and the run would stop, which is a confusing response to a click.
        if not self.channels:
            sender = self.sender()
            blocked = sender.blockSignals(True)
            sender.setChecked(True)
            sender.blockSignals(blocked)
            return
        self.changed.emit()

    def _on_window_changed(self) -> None:
        # Keep the window non-degenerate. An inverted or empty one raises
        # CalibrationError on the worker thread, which would stop the run.
        step = self.low_v.singleStep()
        if self.high_v.value() <= self.low_v.value():
            if self.sender() is self.low_v:
                self.high_v.setValue(min(self.low_v.value() + step, self.high_v.maximum()))
            else:
                self.low_v.setValue(max(self.high_v.value() - step, self.low_v.minimum()))
        self.changed.emit()
