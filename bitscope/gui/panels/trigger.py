"""Trigger: which channel, what level, which edge, and where in the window."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QSizePolicy,
    QSlider,
)

if TYPE_CHECKING:
    from bitscope.gui.acquisition import AcquisitionSettings

#: How long to wait for a trigger before capturing anyway, in seconds. Finite
#: on purpose: with no timeout a run that never triggers cannot be stopped by
#: the user, because the worker is blocked inside a capture that never returns.
AUTO_TIMEOUT_S = 0.1


class TriggerPanel(QGroupBox):
    """Trigger source, level, edge and position.

    Parameters
    ----------
    parent : QWidget, optional

    Attributes
    ----------
    changed : Signal
        Emitted when any control moves.
    """

    changed = Signal()

    def __init__(self, parent=None):
        super().__init__("Trigger", parent)

        self.source = QComboBox()
        self.source.addItems(["A", "B"])
        self.source.currentIndexChanged.connect(self.changed)

        self.level_v = QDoubleSpinBox()
        self.level_v.setDecimals(2)
        self.level_v.setSingleStep(0.1)
        self.level_v.setSuffix(" V")
        self.level_v.setRange(-100.0, 100.0)
        self.level_v.setValue(1.65)
        self.level_v.valueChanged.connect(self.changed)

        self.falling = QCheckBox("Falling edge")
        self.falling.toggled.connect(self.changed)

        self.position = QSlider(Qt.Orientation.Horizontal)
        self.position.setRange(0, 100)
        self.position.setValue(25)
        self.position.setToolTip("Percentage of the window captured before the trigger")
        self.position.valueChanged.connect(self.changed)

        self.auto = QCheckBox("Auto")
        self.auto.setChecked(True)
        self.auto.setToolTip(
            "Capture anyway after a short wait if no trigger arrives. Turning "
            "this off means a run that never triggers cannot be stopped."
        )
        self.auto.toggled.connect(self.changed)

        # A QCheckBox only accepts clicks within its indicator and text, but a
        # form layout would stretch it across the whole row -- so the rest of
        # the row looks like part of the control and silently ignores clicks.
        # Let each box hug its contents instead.
        for box in (self.falling, self.auto):
            box.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)

        layout = QFormLayout(self)
        layout.addRow("Source", self.source)
        layout.addRow("Level", self.level_v)
        layout.addRow("Edge", self.falling)
        layout.addRow("Position", self.position)
        layout.addRow("", self.auto)

    def set_window(self, low_v: float, high_v: float) -> None:
        """Bound the level control by the current input window.

        A level outside the window can never be crossed, so the trigger would
        never fire --- which looks like a broken instrument rather than a
        setting.

        Parameters
        ----------
        low_v, high_v : float
            The input window now in force.
        """
        blocked = self.level_v.blockSignals(True)
        self.level_v.setRange(low_v, high_v)
        self.level_v.blockSignals(blocked)

    def restrict_sources(self, channels: tuple[str, ...]) -> None:
        """Offer only channels that are actually being captured.

        Triggering on a channel that is not captured is rejected by the driver,
        so it should not be selectable.

        Parameters
        ----------
        channels : tuple of str
            The channels currently enabled.
        """
        wanted = list(channels) or ["A"]
        current = self.source.currentText()
        if [self.source.itemText(i) for i in range(self.source.count())] == wanted:
            return
        blocked = self.source.blockSignals(True)
        self.source.clear()
        self.source.addItems(wanted)
        if current in wanted:
            self.source.setCurrentText(current)
        self.source.blockSignals(blocked)
        if self.source.currentText() != current:
            self.changed.emit()

    def apply_to(self, settings: AcquisitionSettings) -> AcquisitionSettings:
        """Return *settings* with the trigger configuration applied."""
        return settings.replace(
            trigger=self.source.currentText() or None,
            trigger_level_v=self.level_v.value(),
            trigger_falling=self.falling.isChecked(),
            trigger_position=self.position.value() / 100.0,
            timeout_s=AUTO_TIMEOUT_S if self.auto.isChecked() else None,
        )
