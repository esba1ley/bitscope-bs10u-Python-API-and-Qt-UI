"""The application window.

Holds the plot, the control panels and the status bar, and does exactly one
interesting thing: it is the only place that knows about more than one panel.
Panels are independent of each other by construction --- each turns its widget
state into a settings object and nothing else --- so anything that couples two
of them lives here, visibly, rather than being spread between them.
"""

from __future__ import annotations

import argparse
import sys

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QDockWidget,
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
    GeneratorSettings,
    InstrumentInfo,
)
from bitscope.gui.panels import (
    ChannelPanel,
    GeneratorPanel,
    MeterPanel,
    TimebasePanel,
    TriggerPanel,
)
from bitscope.gui.views import ScopeView, SpectrumView, WaterfallView, XYView

#: Shown whenever an axis is self-consistent but not traceable to a reference.
UNCALIBRATED_BADGE = "uncalibrated unit: typical constants"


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
        self.spectrum = SpectrumView()
        self.waterfall = WaterfallView()
        self.xy = XYView()
        #: The optional displays, keyed by the name used in the View menu.
        self.extra_views = {
            "Spectrum": self.spectrum,
            "Waterfall": self.waterfall,
            "X/Y": self.xy,
        }
        self.timebase = TimebasePanel()
        self.channels = ChannelPanel()
        self.trigger = TriggerPanel()
        self.generator = GeneratorPanel()
        self.meters = MeterPanel()
        self.panels = (self.timebase, self.channels, self.trigger)

        self.run_button = QPushButton("Run")
        self.run_button.setCheckable(True)
        self.single_button = QPushButton("Single")

        buttons = QHBoxLayout()
        buttons.addWidget(self.run_button)
        buttons.addWidget(self.single_button)

        side = QVBoxLayout()
        side.addLayout(buttons)
        for panel in (self.timebase, self.channels, self.trigger, self.generator):
            side.addWidget(panel)
        side.addStretch(1)
        side_widget = QWidget()
        side_widget.setLayout(side)
        side_widget.setFixedWidth(300)

        plot_column = QVBoxLayout()
        plot_column.addWidget(self.view, 1)
        plot_column.addWidget(self.meters)

        body = QHBoxLayout()
        body.addWidget(side_widget)
        body.addLayout(plot_column, 1)
        central = QWidget()
        central.setLayout(body)
        self.setCentralWidget(central)

        self.docks = self._build_docks()

        self.device_label = QLabel("opening...")
        self.captures_label = QLabel("")
        self.calibration_label = QLabel(UNCALIBRATED_BADGE)
        # Hidden until an instrument says what it is: nothing is open yet, so
        # there is no unit for the badge to describe. _on_opened decides.
        self.calibration_label.setHidden(True)
        # Says what the badge means, not why it is showing on any particular
        # day. It named the 2026-09 causes -- an assumed generator amplitude
        # and an inherited sample clock -- and kept naming them after both were
        # measured and the badge itself had stopped appearing.
        self.calibration_label.setToolTip(
            "Typical constants for this model are in use for at least one axis: "
            "the units file has no trusted entry for this unit's clock, converter "
            "or channel corrections. Ratios and shapes are trustworthy; absolute "
            "magnitudes are not."
        )
        #: Whether an instrument has opened, so that a failure to open can be
        #: told apart from one during acquisition (which leaves it open).
        self._instrument_open = False
        status = QStatusBar()
        status.addWidget(self.device_label)
        status.addWidget(self.captures_label, 1)
        status.addPermanentWidget(self.calibration_label)
        self.setStatusBar(status)

        self._connect()
        self.set_controls_enabled(False)
        if autostart:
            self.controller.start()

    # -- optional displays -------------------------------------------------

    def _build_docks(self) -> dict[str, QDockWidget]:
        """Put each optional display in a dock, hidden, and add a View menu.

        Docks rather than tabs: a spectrum is most useful *while* watching the
        waveform it came from, and tabs would make the two mutually exclusive.
        Hidden by default because each costs an FFT or a raster update per
        frame, and because a first-time window full of empty plots explains
        nothing.
        """
        menu = self.menuBar().addMenu("&View")
        docks = {}
        for title, view in self.extra_views.items():
            dock = QDockWidget(title, self)
            dock.setObjectName(f"dock{title.replace('/', '')}")
            dock.setWidget(view)
            dock.setAllowedAreas(
                Qt.DockWidgetArea.RightDockWidgetArea | Qt.DockWidgetArea.BottomDockWidgetArea
            )
            self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, dock)
            dock.hide()
            menu.addAction(dock.toggleViewAction())
            docks[title] = dock
        # Stack them, so opening two does not halve the width of each.
        previous = None
        for dock in docks.values():
            if previous is not None:
                self.tabifyDockWidget(previous, dock)
            previous = dock
        return docks

    # -- wiring ------------------------------------------------------------

    def _connect(self) -> None:
        worker = self.controller.worker
        worker.opened.connect(self._on_opened)
        worker.traceReady.connect(self.view.show_traces)
        worker.traceReady.connect(self.meters.show_traces)
        for view in self.extra_views.values():
            worker.traceReady.connect(view.show_traces)
        worker.traceReady.connect(self._on_trace)
        worker.failed.connect(self._on_failed)
        worker.runningChanged.connect(self._on_running_changed)
        worker.generatorChanged.connect(self.generator.show_actual)

        for panel in self.panels:
            panel.changed.connect(self.push_settings)
        self.generator.changed.connect(self.controller.set_generator)

        self.run_button.toggled.connect(self._on_run_toggled)
        self.single_button.clicked.connect(self.controller.single)

    def set_controls_enabled(self, enabled: bool) -> None:
        """Enable or disable everything that needs an open instrument."""
        for widget in (
            self.run_button,
            self.single_button,
            self.generator,
            *self.panels,
        ):
            widget.setEnabled(enabled)

    def current_settings(self) -> AcquisitionSettings:
        """Fold every panel over the worker's current settings.

        Returns
        -------
        ~bitscope.gui.acquisition.AcquisitionSettings
            What the controls collectively describe.
        """
        settings = self.controller.worker.settings
        for panel in self.panels:
            settings = panel.apply_to(settings)
        return settings

    def push_settings(self) -> None:
        """Send the controls' combined state to the worker.

        The panels are deliberately ignorant of one another, so the two places
        they interact are resolved here: the trigger level is bounded by the
        input window, and the trigger source is restricted to channels that are
        actually being captured. Both are invalid combinations the driver would
        otherwise reject mid-run, stopping acquisition over a setting.

        Every view is cleared too. A display holding frames captured under the
        previous settings --- a persistence trail at a different timebase, say
        --- is not merely stale but wrong: the old frames are drawn at a
        different scale from the new ones and nothing on screen says so.
        """
        self.trigger.set_window(*self.channels.window_v)
        self.trigger.restrict_sources(self.channels.channels)
        for view in (self.view, *self.extra_views.values()):
            view.clear()
        self.controller.configure(self.current_settings())

    # -- slots, all on the GUI thread --------------------------------------

    def _on_opened(self, info: InstrumentInfo) -> None:
        # Without a label, unit_label *is* the serial; "BSX (BSX)" says nothing.
        if info.serial is None or info.unit_label == info.serial:
            unit = info.unit_label
        else:
            unit = f"{info.unit_label} ({info.serial})"
        self._instrument_open = True
        self.device_label.setText(f"{info.revision} \u00b7 {unit} on {info.port}")
        self.channels.set_limits(info)
        self.set_controls_enabled(True)
        absolute = info.volts_are_absolute and info.seconds_are_absolute
        self.calibration_label.setText("" if absolute else UNCALIBRATED_BADGE)
        self.calibration_label.setHidden(absolute)
        self.push_settings()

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
        if not self._instrument_open:
            # Nothing opened, so there is no unit for the badge to describe.
            self.calibration_label.setHidden(True)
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

    # -- shutdown ----------------------------------------------------------

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt's name
        """Stop the generator, close the instrument and stop its thread."""
        if self.generator.enabled.isChecked():
            self.controller.set_generator(GeneratorSettings(enabled=False))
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
        "--serial",
        default=None,
        help="serial number of the unit to open; needed when several are attached",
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
    if args.port is not None and args.serial is not None:
        build_parser().error("give a port or --serial, not both")
    window = MainWindow(
        AcquisitionWorker(port=args.port, settings=settings, serial=args.serial)
    )
    window.resize(1200, 700)
    window.show()
    return application.exec()


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
