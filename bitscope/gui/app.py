"""The application window.

M2 is deliberately minimal: open the instrument, run / stop / single, one
channel, one plot. Its job is to prove the threading contract before any UI
complexity is layered on top. Timebase, trigger and window controls are M3.
"""

from __future__ import annotations

import argparse
import sys

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QStatusBar,
    QVBoxLayout,
    QWidget,
)

from bitscope.gui.acquisition import (
    AcquisitionController,
    AcquisitionSettings,
    AcquisitionWorker,
)
from bitscope.gui.views import ScopeView

#: Shown whenever an axis is self-consistent but not traceable to a reference.
UNCALIBRATED_BADGE = "volts and seconds are uncalibrated"


class MainWindow(QMainWindow):
    """The oscilloscope window.

    Parameters
    ----------
    worker : ~bitscope.gui.acquisition.AcquisitionWorker
        The worker to drive. Must not already have been moved to a thread ---
        this window's controller does that.
    autostart : bool
        Whether to open the instrument immediately. Tests that want to inspect
        the wiring before anything touches hardware pass ``False``.
    """

    def __init__(self, worker: AcquisitionWorker, autostart: bool = True):
        super().__init__()
        self.setWindowTitle("BitScope")
        self.controller = AcquisitionController(worker)
        self.view = ScopeView()

        self.run_button = QPushButton("Run")
        self.run_button.setCheckable(True)
        self.run_button.setEnabled(False)
        self.single_button = QPushButton("Single")
        self.single_button.setEnabled(False)
        self.both_channels = QCheckBox("Channel B")
        self.both_channels.setEnabled(False)

        controls = QHBoxLayout()
        controls.addWidget(self.run_button)
        controls.addWidget(self.single_button)
        controls.addWidget(self.both_channels)
        controls.addStretch(1)

        body = QVBoxLayout()
        body.addLayout(controls)
        body.addWidget(self.view, 1)
        central = QWidget()
        central.setLayout(body)
        self.setCentralWidget(central)

        self.device_label = QLabel("opening...")
        self.captures_label = QLabel("")
        self.calibration_label = QLabel(UNCALIBRATED_BADGE)
        self.calibration_label.setToolTip(
            "The converter scale rests on an assumed generator amplitude, and the "
            "sample clock is inherited rather than measured. Ratios and shapes are "
            "trustworthy; absolute magnitudes are not."
        )
        status = QStatusBar()
        status.addWidget(self.device_label)
        status.addWidget(self.captures_label, 1)
        status.addPermanentWidget(self.calibration_label)
        self.setStatusBar(status)

        self._connect()
        if autostart:
            self.controller.start()

    # -- wiring ------------------------------------------------------------

    def _connect(self) -> None:
        worker = self.controller.worker
        worker.opened.connect(self._on_opened)
        worker.traceReady.connect(self.view.show_traces)
        worker.traceReady.connect(self._on_trace)
        worker.failed.connect(self._on_failed)
        worker.runningChanged.connect(self._on_running_changed)

        self.run_button.toggled.connect(self._on_run_toggled)
        self.single_button.clicked.connect(self.controller.single)
        self.both_channels.toggled.connect(self._on_channels_changed)

    # -- slots, all on the GUI thread --------------------------------------

    def _on_opened(self, revision: str, port: str) -> None:
        self.device_label.setText(f"{revision} on {port}")
        for button in (self.run_button, self.single_button, self.both_channels):
            button.setEnabled(True)

    def _on_trace(self, _traces: object) -> None:
        stats = self.controller.worker.statistics
        parts = [f"{stats.captures} captures"]
        if stats.timeouts:
            parts.append(f"{stats.timeouts} untriggered")
        if self.view.dropped:
            parts.append(f"{self.view.dropped} frames dropped")
        self.captures_label.setText(", ".join(parts))

    def _on_failed(self, message: str) -> None:
        self.device_label.setText(message)
        self.run_button.setChecked(False)

    def _on_running_changed(self, running: bool) -> None:
        # The worker is the authority on whether a run is in progress -- it
        # stops itself on a failure -- so the button follows it rather than
        # the other way round. Blocked to avoid re-entering _on_run_toggled.
        blocked = self.run_button.blockSignals(True)
        self.run_button.setChecked(running)
        self.run_button.blockSignals(blocked)
        self.run_button.setText("Stop" if running else "Run")
        self.single_button.setEnabled(not running)

    def _on_run_toggled(self, checked: bool) -> None:
        if checked:
            self.controller.run()
        else:
            self.controller.stop()

    def _on_channels_changed(self, both: bool) -> None:
        channels = ("A", "B") if both else ("A",)
        self.controller.configure(self.controller.worker.settings.replace(channels=channels))
        self.view.clear()

    # -- shutdown ----------------------------------------------------------

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt's name
        """Close the instrument and stop its thread before the window goes."""
        self.controller.shutdown()
        super().closeEvent(event)


def build_parser() -> argparse.ArgumentParser:
    """Return the command-line parser.

    Returns
    -------
    argparse.ArgumentParser
    """
    parser = argparse.ArgumentParser(
        prog="bitscope-scope", description="Real-time oscilloscope for the BitScope BS10U."
    )
    parser.add_argument(
        "port", nargs="?", default=None, help="device node; omit to discover one"
    )
    parser.add_argument(
        "--duration", type=float, default=1e-3, help="capture window in seconds"
    )
    parser.add_argument("--samples", type=int, default=1000, help="samples per capture")
    return parser


def main(argv: list[str] | None = None) -> int:
    """Run the application.

    Parameters
    ----------
    argv : list of str, optional
        Arguments, defaulting to :data:`sys.argv`.

    Returns
    -------
    int
        Process exit status.
    """
    args = build_parser().parse_args(argv)
    application = QApplication.instance() or QApplication(sys.argv[:1])
    QApplication.setAttribute(Qt.ApplicationAttribute.AA_UseHighDpiPixmaps, True)

    settings = AcquisitionSettings(duration_s=args.duration, samples=args.samples)
    window = MainWindow(AcquisitionWorker(port=args.port, settings=settings))
    window.resize(1000, 600)
    window.show()
    return application.exec()


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
