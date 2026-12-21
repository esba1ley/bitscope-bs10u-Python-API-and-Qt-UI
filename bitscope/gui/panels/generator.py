"""The built-in waveform generator.

Unlike the other panels this one does not contribute to
:class:`~bitscope.gui.acquisition.AcquisitionSettings`: the generator is a
separate facility on the same instrument, with its own worker slot. It follows
the same shape otherwise --- widget state in, a frozen value object out.
"""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
)

from bitscope.generator import Waveform
from bitscope.gui.acquisition import GeneratorSettings

#: Output range the generator can physically reach. It is unipolar --- it
#: swings between ground and the 3.3 V rail and cannot go below zero. Enforced
#: as a hard bound rather than left as a convention, because asking for a
#: negative output silently clips.
OUTPUT_LIMITS_V = (0.0, 3.3)


class GeneratorPanel(QGroupBox):
    """Waveform, frequency and output range for the built-in generator.

    Parameters
    ----------
    parent : QWidget, optional

    Attributes
    ----------
    changed : Signal
        Emitted with a :class:`~bitscope.gui.acquisition.GeneratorSettings`
        whenever the user alters something.
    """

    changed = Signal(object)

    def __init__(self, parent=None):
        super().__init__("Generator", parent)

        # A checkable button, not a check box. QCheckBox accepts clicks only
        # inside SE_CheckBoxClickRect -- its indicator and text -- but a form
        # layout stretches the field widget across the row, leaving most of
        # what looks like the control dead to the mouse. A QPushButton takes a
        # click anywhere on its surface.
        self.enabled = QPushButton("Output off")
        self.enabled.setCheckable(True)
        self.enabled.toggled.connect(self._on_toggled)

        self.waveform = QComboBox()
        for shape in Waveform:
            self.waveform.addItem(shape.name.title(), shape)
        self.waveform.currentIndexChanged.connect(self._emit)

        self.frequency_hz = QDoubleSpinBox()
        self.frequency_hz.setRange(1.0, 100_000.0)
        self.frequency_hz.setDecimals(1)
        self.frequency_hz.setValue(1000.0)
        self.frequency_hz.setSuffix(" Hz")
        self.frequency_hz.setSingleStep(100.0)
        self.frequency_hz.valueChanged.connect(self._emit)

        self.low_v = QDoubleSpinBox()
        self.high_v = QDoubleSpinBox()
        for box, value in ((self.low_v, 0.0), (self.high_v, 3.3)):
            box.setRange(*OUTPUT_LIMITS_V)
            box.setDecimals(2)
            box.setSingleStep(0.1)
            box.setSuffix(" V")
            box.setValue(value)
            box.valueChanged.connect(self._emit)

        amplitude = QHBoxLayout()
        amplitude.addWidget(self.low_v)
        amplitude.addWidget(QLabel("to"))
        amplitude.addWidget(self.high_v)

        #: Shows the frequency the device settled on, which the wavetable
        #: length quantises and which can differ visibly from the request.
        self.actual = QLabel("--")
        self.actual.setToolTip("The frequency the device settled on")

        layout = QFormLayout(self)
        layout.addRow(self.enabled)
        layout.addRow("Shape", self.waveform)
        layout.addRow("Frequency", self.frequency_hz)
        layout.addRow("Range", amplitude)
        layout.addRow("Actual", self.actual)

    # -- state -------------------------------------------------------------

    def settings(self) -> GeneratorSettings:
        """Return what the widgets currently describe."""
        return GeneratorSettings(
            enabled=self.enabled.isChecked(),
            frequency_hz=self.frequency_hz.value(),
            waveform=self.waveform.currentData(),
            low_v=self.low_v.value(),
            high_v=self.high_v.value(),
        )

    def show_actual(self, settings: GeneratorSettings) -> None:
        """Display the frequency the device reported back.

        Parameters
        ----------
        settings : ~bitscope.gui.acquisition.GeneratorSettings
            As resolved by the worker, with ``frequency_hz`` set to what the
            device settled on.
        """
        if not settings.enabled:
            self.actual.setText("off")
            return
        requested = self.frequency_hz.value()
        error = settings.frequency_hz - requested
        text = f"{settings.frequency_hz:,.1f} Hz"
        if requested and abs(error) / requested > 1e-4:
            text += f"  ({error:+.1f} Hz)"
        self.actual.setText(text)

    # -- internals ---------------------------------------------------------

    def _on_toggled(self, checked: bool) -> None:
        self.enabled.setText("Output on" if checked else "Output off")
        self._emit()

    def _emit(self) -> None:
        if self.high_v.value() <= self.low_v.value():
            step = self.low_v.singleStep()
            if self.sender() is self.low_v:
                self.high_v.setValue(min(self.low_v.value() + step, OUTPUT_LIMITS_V[1]))
            else:
                self.low_v.setValue(max(self.high_v.value() - step, OUTPUT_LIMITS_V[0]))
        self.changed.emit(self.settings())
