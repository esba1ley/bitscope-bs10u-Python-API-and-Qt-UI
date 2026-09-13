"""The scope view and the main window.

The view is tested for the property that matters and is easy to get wrong:
acquisition rate and display rate are independent, so traces arriving faster
than the refresh must be *dropped*, not queued into a backlog that grows without
bound and shows the user a signal from ten seconds ago.
"""

from __future__ import annotations

import numpy as np
import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyqtgraph")

from bitscope.capture import TraceStatus
from bitscope.gui.app import UNCALIBRATED_BADGE, MainWindow, build_parser
from bitscope.gui.views import ScopeView
from bitscope.scope import Trace, TraceSet

pytestmark = pytest.mark.gui


def make_traces(channels=("A",), n=200, volts_absolute=False, seconds_absolute=False):
    """Build a TraceSet of clean sinusoids, one per channel."""
    seconds = np.linspace(-1e-4, 3e-4, n)
    traces = {}
    for index, name in enumerate(channels):
        traces[name] = Trace(
            channel=name,
            volts=1.65 + 1.65 * np.sin(2 * np.pi * 1000 * seconds + index),
            seconds=seconds,
            counts=np.zeros(n, dtype=np.int64),
            sample_rate_hz=n / 4e-4,
            trigger_index=n // 4,
            cause=TraceStatus.Done,
            window_v=(-1.0, 4.5),
            volts_are_absolute=volts_absolute,
            seconds_are_absolute=seconds_absolute,
        )
    return TraceSet(traces=traces, cause=TraceStatus.Done)


@pytest.fixture
def view(qtbot):
    """Return a ScopeView registered with qtbot, so it is destroyed cleanly."""
    widget = ScopeView(refresh_hz=60.0)
    qtbot.addWidget(widget)
    return widget


class TestThrottling:
    """Display rate is decoupled from acquisition rate."""

    def test_a_trace_is_drawn_on_the_refresh_timer(self, view, qtbot):
        with qtbot.waitSignal(view.framePainted, timeout=2000):
            view.show_traces(make_traces())
        assert view.painted == 1

    def test_traces_arriving_faster_than_the_refresh_are_dropped(self, view, qtbot):
        for _ in range(20):
            view.show_traces(make_traces())
        assert view.dropped == 19, (
            "only the newest trace should survive to the next repaint; a backlog "
            "would show the user stale data and grow without bound"
        )
        with qtbot.waitSignal(view.framePainted, timeout=2000):
            pass
        assert view.painted == 1

    def test_dropping_does_not_lose_the_most_recent_trace(self, view, qtbot):
        view.show_traces(make_traces(channels=("A",)))
        view.show_traces(make_traces(channels=("A", "B")))
        with qtbot.waitSignal(view.framePainted, timeout=2000):
            pass
        assert set(view._curves) == {"A", "B"}

    def test_an_idle_view_does_not_repaint(self, view, qtbot):
        qtbot.wait(120)
        assert view.painted == 0


class TestCurves:
    """One curve per channel, carrying that channel's data."""

    def test_one_curve_per_channel(self, view, qtbot):
        with qtbot.waitSignal(view.framePainted, timeout=2000):
            view.show_traces(make_traces(channels=("A", "B")))
        assert set(view._curves) == {"A", "B"}

    def test_dropping_to_one_channel_removes_the_other_curve(self, view, qtbot):
        with qtbot.waitSignal(view.framePainted, timeout=2000):
            view.show_traces(make_traces(channels=("A", "B")))
        with qtbot.waitSignal(view.framePainted, timeout=2000):
            view.show_traces(make_traces(channels=("A",)))
        assert set(view._curves) == {"A"}, "a stale curve would keep drawing old data"

    def test_the_curve_carries_the_trace_data(self, view, qtbot):
        traces = make_traces()
        with qtbot.waitSignal(view.framePainted, timeout=2000):
            view.show_traces(traces)
        x, y = view._curves["A"].getData()
        assert np.allclose(x, traces["A"].seconds)
        assert np.allclose(y, traces["A"].volts)

    def test_clearing_removes_every_curve(self, view, qtbot):
        with qtbot.waitSignal(view.framePainted, timeout=2000):
            view.show_traces(make_traces(channels=("A", "B")))
        view.clear()
        assert not view._curves

    def test_a_nonpositive_refresh_is_refused(self):
        with pytest.raises(ValueError, match="must be positive"):
            ScopeView(refresh_hz=0)


class TestAxisHonesty:
    """An uncalibrated axis that looks calibrated is worse than no reading."""

    @staticmethod
    def _label(view, axis):
        return view.plot.getPlotItem().getAxis(axis).labelText

    def test_axes_say_uncalibrated_while_the_flags_are_false(self, view, qtbot):
        with qtbot.waitSignal(view.framePainted, timeout=2000):
            view.show_traces(make_traces())
        assert "uncalibrated" in self._label(view, "left")
        assert "uncalibrated" in self._label(view, "bottom")

    def test_the_qualifier_disappears_when_the_axes_become_traceable(self, view, qtbot):
        """No GUI change is needed when the bench session lands; this proves it."""
        with qtbot.waitSignal(view.framePainted, timeout=2000):
            view.show_traces(make_traces(volts_absolute=True, seconds_absolute=True))
        assert "uncalibrated" not in self._label(view, "left")
        assert "uncalibrated" not in self._label(view, "bottom")


class TestMainWindow:
    """The window wires the parts together without touching an instrument."""

    def test_the_window_builds_without_touching_hardware(self, qtbot):
        from bitscope.gui.acquisition import AcquisitionWorker

        window = MainWindow(AcquisitionWorker(scope_factory=object), autostart=False)
        qtbot.addWidget(window)
        assert not window.run_button.isEnabled(), "controls must wait for an instrument"
        assert not window.single_button.isEnabled()
        assert window.calibration_label.text() == UNCALIBRATED_BADGE
        window.controller.shutdown()

    def test_the_parser_accepts_a_port_and_capture_settings(self):
        args = build_parser().parse_args(["/dev/cu.usbserial-X", "--samples", "2048"])
        assert args.port == "/dev/cu.usbserial-X"
        assert args.samples == 2048

    def test_the_parser_defaults_to_discovery(self):
        assert build_parser().parse_args([]).port is None
