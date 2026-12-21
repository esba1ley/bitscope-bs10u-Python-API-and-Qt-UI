"""Re-shoot the GUI screenshots in ``docs/_static/`` against a live instrument.

The four GUI figures were originally taken by hand, which is why they drifted:
each one records the state of the driver on the afternoon somebody pressed the
shutter, and nothing re-checks them. By 2026-09-28 all four still showed the
``(uncalibrated)`` qualifiers retired by the 2026-09-20 anchoring, and three of
them showed the widest input window --- the default removed in D-0024 --- with a
grounded channel B reading -0.287 V and a 3.3 V source measuring 3.393 V peak to
peak. The figures were illustrating the defect while the prose described the fix.

This script makes them reproducible. It drives the real :class:`MainWindow`
against the real instrument, sets each figure's controls through the widgets
themselves, waits for the display to settle, and grabs the window.

**Bench setup**, matching what the captions claim:

- the generator looped back to channel A;
- channel B jumpered to ground.

Nothing else may hold the serial port --- close the GUI first (see CLAUDE.md,
"only one process may talk to the instrument at a time").

Usage
-----
::

    python3 spike/shoot_gui_figures.py            # all four, to docs/_static/
    python3 spike/shoot_gui_figures.py scope xy   # just those
    python3 spike/shoot_gui_figures.py --out /tmp # somewhere else first

Run it with the native Qt platform, not ``offscreen``: the figures should show
the widgets a reader will actually see.

**The style and palette are forced** to Fusion and a light palette, so the
result does not depend on whether the host happens to be in dark mode that
afternoon --- which is the same drift that made these figures stale in the first
place. It also matches the matplotlib figures elsewhere in the docs, and gives
the side panel the widths its layout was designed against: under the macOS
style in dark mode the **Widest** button overlaps the window spin box.
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtGui import QPalette
from PySide6.QtWidgets import QApplication

from bitscope.gui.acquisition import AcquisitionSettings, AcquisitionWorker
from bitscope.gui.app import MainWindow

#: Where the documentation looks for them.
DEFAULT_OUT = Path(__file__).resolve().parent.parent / "docs" / "_static"

#: Captures to let run before grabbing. The waterfall needs a full history
#: before it shows anything but empty rows, so it asks for far more.
SETTLE_CAPTURES = 12


@dataclass(frozen=True)
class Figure:
    """One screenshot: the controls to set, and the size to shoot it at."""

    name: str
    filename: str
    size: tuple[int, int]
    duration: str
    samples: int
    waveform: str
    frequency_hz: float
    window_v: tuple[float, float] | None
    dock: str | None = None
    captures: int = SETTLE_CAPTURES
    #: Waterfall only: the frequency span its x axis is bounded to.
    waterfall_range_hz: tuple[float, float] | None = None
    #: Set partway through, to put a visible step in the waterfall's history.
    then_frequency_hz: float | None = None
    then_captures: int = 0
    #: ``(depth, fade, half_life)`` for the view's persistence trail, or
    #: ``None`` to leave persistence switched off. Applied to whichever view
    #: the figure shows: the X/Y dock when one is open, else the scope.
    persistence: tuple[int, bool, float] | None = None
    #: Whether channel B is captured. Off for a figure about one trace.
    channel_b: bool = True
    #: Trigger level. The panel's own default except where a figure wants the
    #: trigger deliberately unreachable --- see the persistence figure.
    trigger_level_v: float = 1.65


FIGURES = (
    Figure(
        name="scope",
        filename="gui_m3_scope.png",
        size=(1200, 700),
        duration="2 ms",
        samples=2000,
        waveform="Triangle",
        frequency_hz=2000.0,
        # The window the original was shot at, and still a sensible one: clear
        # of the converter's saturation knee, snug around a 0 .. 3.3 V source.
        window_v=(-0.5, 4.0),
    ),
    Figure(
        name="spectrum",
        filename="gui_m4_spectrum.png",
        size=(1500, 900),
        duration="20 ms",
        samples=6000,
        waveform="Sine",
        frequency_hz=3000.0,
        window_v=(-0.5, 4.0),
        dock="Spectrum",
    ),
    Figure(
        name="waterfall",
        filename="gui_m4_views.png",
        size=(1500, 900),
        duration="20 ms",
        samples=6000,
        waveform="Sine",
        frequency_hz=1000.0,
        window_v=(-0.5, 4.0),
        dock="Waterfall",
        waterfall_range_hz=(200.0, 60000.0),
        # The caption describes a step from 1 kHz to 3 kHz about 25 captures
        # back, so the history is built in two halves and the total is kept
        # near 30 rows --- the waterfall draws only the rows it has filled, so
        # a long run would push the step off the top of the caption's claim.
        captures=6,
        then_frequency_hz=3000.0,
        then_captures=25,
    ),
    Figure(
        name="xy",
        filename="gui_m4_xy.png",
        size=(1500, 900),
        duration="2 ms",
        samples=2000,
        waveform="Sine",
        frequency_hz=1000.0,
        window_v=(-0.5, 4.0),
        dock="X/Y",
        # Long enough to fill the 24-frame trail, so the figure shows a full
        # trail rather than a partial one being built.
        captures=30,
        persistence=(24, True, 8.0),
    ),
    Figure(
        name="persistence",
        filename="gui_m5_persistence.png",
        size=(1200, 700),
        duration="2 ms",
        samples=2000,
        waveform="Sine",
        frequency_hz=1000.0,
        window_v=(-0.5, 4.0),
        # One channel: B is grounded and contributes nothing to a figure about
        # what a trail looks like.
        channel_b=False,
        # Deliberately above the signal's peak, so nothing ever triggers and
        # Auto returns each capture at whatever phase it happened to start on.
        # That is the whole figure: a crystal-stable generator behind a working
        # trigger overlays every frame exactly, and the trail is then invisible.
        trigger_level_v=4.0,
        captures=30,
        persistence=(24, True, 8.0),
    ),
)


def _use_light_fusion(application: QApplication) -> None:
    """Pin the look, so a figure does not record the host's current theme."""
    application.setStyle("Fusion")
    # Fusion's own default palette follows the system, so it is spelled out
    # rather than assumed. Only the roles the window actually uses are set.
    palette = QPalette()
    for role, colour in (
        (QPalette.ColorRole.Window, "#efefef"),
        (QPalette.ColorRole.WindowText, "#000000"),
        (QPalette.ColorRole.Base, "#ffffff"),
        (QPalette.ColorRole.AlternateBase, "#e8e8e8"),
        (QPalette.ColorRole.Text, "#000000"),
        (QPalette.ColorRole.Button, "#efefef"),
        (QPalette.ColorRole.ButtonText, "#000000"),
        (QPalette.ColorRole.ToolTipBase, "#ffffdc"),
        (QPalette.ColorRole.ToolTipText, "#000000"),
        (QPalette.ColorRole.Highlight, "#308cc6"),
        (QPalette.ColorRole.HighlightedText, "#ffffff"),
    ):
        palette.setColor(role, colour)
    application.setPalette(palette)


def _pump(milliseconds: int) -> None:
    """Run the event loop for a while, so the GUI actually repaints."""
    loop = QEventLoop()
    QTimer.singleShot(milliseconds, loop.quit)
    loop.exec()


def _wait_for(predicate, timeout_ms: int = 30_000, description: str = "condition") -> None:
    """Pump the event loop until *predicate* holds, or give up loudly."""
    waited = 0
    while not predicate():
        if waited >= timeout_ms:
            raise TimeoutError(f"timed out after {timeout_ms} ms waiting for {description}")
        _pump(50)
        waited += 50


def _apply(window: MainWindow, figure: Figure) -> None:
    """Set one figure's controls through the widgets a user would use."""
    window.timebase.duration.setCurrentText(figure.duration)
    window.timebase.samples.setValue(figure.samples)

    window.channels.channel_b.setChecked(figure.channel_b)
    if figure.window_v is not None:
        low, high = figure.window_v
        # High first: the panel pushes an inverted window apart, and coming
        # from a narrower selection the low would otherwise drag the high up.
        window.channels.high_v.setValue(high)
        window.channels.low_v.setValue(low)

    # After the window: the window bounds the trigger level, so a level set
    # first would be pulled back inside whatever window preceded it.
    window.trigger.level_v.setValue(figure.trigger_level_v)

    window.generator.waveform.setCurrentText(figure.waveform)
    window.generator.frequency_hz.setValue(figure.frequency_hz)
    window.generator.enabled.setChecked(True)

    # Last: changing a panel pushes settings, which clears every view and so
    # would throw away a trail configured before it.
    if figure.persistence is not None:
        depth, fade, half_life = figure.persistence
        view = window.extra_views[figure.dock] if figure.dock else window.view
        view.persistence.persist.setChecked(True)
        view.persistence.depth.setValue(depth)
        view.persistence.fade.setChecked(fade)
        view.persistence.half_life.setValue(half_life)


def shoot(window: MainWindow, figure: Figure, out: Path) -> Path:
    """Set up, settle, and grab one figure. Returns the file written."""
    print(f"  {figure.name}: ", end="", flush=True)

    for title, dock in window.docks.items():
        dock.setVisible(title == figure.dock)
    window.resize(*figure.size)

    # Each figure starts from nothing. The waterfall accumulates across runs,
    # so without this it shows the *previous* figure's captures banded beneath
    # its own and the caption's "about 25 captures ago" stops being true.
    for view in (window.view, *window.extra_views.values()):
        view.clear()

    _apply(window, figure)
    if figure.waterfall_range_hz is not None:
        low, high = figure.waterfall_range_hz
        window.waterfall.frequency_range.high.setValue(high)
        window.waterfall.frequency_range.low.setValue(low)
    _pump(200)

    baseline = window.controller.worker.statistics.captures
    window.run_button.setChecked(True)

    def settled() -> bool:
        return window.controller.worker.statistics.captures - baseline >= figure.captures

    _wait_for(settled, description=f"{figure.captures} captures")

    if figure.then_frequency_hz is not None:
        window.generator.frequency_hz.setValue(figure.then_frequency_hz)
        mark = window.controller.worker.statistics.captures
        _wait_for(
            lambda: window.controller.worker.statistics.captures - mark >= figure.then_captures,
            description=f"{figure.then_captures} captures after the step",
        )

    _pump(400)

    # Grabbed while still running, as the originals were: the button reading
    # "Stop" is what a live instrument looks like, and a stopped window invites
    # the reader to wonder why. The view is throttled, so the frame is stable.
    path = out / figure.filename
    grabbed = window.grab().save(str(path))
    window.run_button.setChecked(False)
    _pump(200)
    if not grabbed:
        raise RuntimeError(f"could not write {path}")
    print(f"wrote {path.name} ({figure.size[0]}x{figure.size[1]})")
    return path


def build_parser() -> argparse.ArgumentParser:
    """Command-line interface."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "figures",
        nargs="*",
        choices=[figure.name for figure in FIGURES] or None,
        help="which figures to shoot; default is all of them",
    )
    parser.add_argument("--port", default=None, help="serial port, if discovery is ambiguous")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="output directory")
    return parser


def main(argv: list[str] | None = None) -> int:
    """Shoot the requested figures."""
    args = build_parser().parse_args(argv)
    wanted = [f for f in FIGURES if not args.figures or f.name in args.figures]

    application = QApplication.instance() or QApplication(sys.argv[:1])
    _use_light_fusion(application)

    worker = AcquisitionWorker(
        port=args.port, settings=AcquisitionSettings(duration_s=2e-3, samples=2000)
    )
    window = MainWindow(worker)
    window.show()
    # The label, not worker.scope: the scope exists on the worker thread before
    # the opened signal has crossed to the GUI, and the figures want the GUI's
    # own state settled.
    _wait_for(
        lambda: window.run_button.isEnabled(),
        description="the instrument to open",
    )
    print(f"opened {window.device_label.text()}")

    try:
        for figure in wanted:
            shoot(window, figure, args.out)
    finally:
        window.generator.enabled.setChecked(False)
        _pump(200)
        window.controller.shutdown()
        _pump(200)
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
