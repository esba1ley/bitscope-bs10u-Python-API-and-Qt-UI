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


def make_traces(
    channels=("A",),
    n=200,
    volts_absolute=False,
    seconds_absolute=False,
    span_s=4e-4,
    frequency_hz=1000.0,
):
    """Build a TraceSet of clean sinusoids, one per channel.

    ``span_s`` defaults to well under one cycle, which is fine for drawing but
    far too short to estimate a frequency from --- the FFT bin spacing is
    ``1 / span_s``. Callers measuring frequency must ask for several cycles.
    """
    seconds = np.linspace(-span_s / 4, 3 * span_s / 4, n)
    traces = {}
    for index, name in enumerate(channels):
        traces[name] = Trace(
            channel=name,
            volts=1.65 + 1.65 * np.sin(2 * np.pi * frequency_hz * seconds + index),
            seconds=seconds,
            counts=np.zeros(n, dtype=np.int64),
            sample_rate_hz=n / span_s,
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

    def test_one_uncalibrated_channel_qualifies_the_shared_axis(self, view, qtbot):
        """Two traces, one Y axis: the label must be the conservative answer.

        Per-channel correction (D-0022) made ``volts_are_absolute`` a property
        of the trace, not of the device, so a set can be mixed. Labelled from
        whichever trace was drawn last --- "B", since the channels sort --- the
        axis would claim a traceability channel A does not have.
        """
        traces = make_traces(channels=("A", "B"), volts_absolute=True, seconds_absolute=True)
        object.__setattr__(traces["A"], "volts_are_absolute", False)
        with qtbot.waitSignal(view.framePainted, timeout=2000):
            view.show_traces(traces)
        assert "uncalibrated" in self._label(view, "left"), (
            "the axis vouched for a channel that is not calibrated"
        )
        assert "uncalibrated" not in self._label(view, "bottom"), (
            "the time axis is traceable on both traces and should say so"
        )


@pytest.fixture
def window(qtbot):
    """Return a MainWindow that has not opened anything."""
    from bitscope.gui.acquisition import AcquisitionWorker

    made = MainWindow(AcquisitionWorker(scope_factory=object), autostart=False)
    qtbot.addWidget(made)
    yield made
    made.controller.shutdown()


class TestMainWindow:
    """The window wires the parts together without touching an instrument."""

    def test_the_window_builds_without_touching_hardware(self, window):
        assert not window.run_button.isEnabled(), "controls must wait for an instrument"
        assert not window.single_button.isEnabled()

    def test_the_badge_waits_for_an_instrument(self, window):
        """Nothing is open, so there is no unit to call uncalibrated yet."""
        assert window.calibration_label.isHidden()
        assert "typical constants" in window.calibration_label.toolTip().lower()

    def test_a_failed_open_leaves_the_badge_hidden(self, window):
        window._on_failed("could not open the instrument: no BitScope found")
        assert window.calibration_label.isHidden()

    def test_a_failure_after_opening_keeps_the_badge(self, window):
        """A capture failure leaves the unit open; the badge still describes it."""
        from bitscope.gui.acquisition import InstrumentInfo

        window._on_opened(
            InstrumentInfo("BS001003", "/dev/fake", widest_window_v=(-5.22, 8.03))
        )
        window._on_failed("capture failed: timeout")
        assert window.calibration_label.text() == UNCALIBRATED_BADGE
        assert not window.calibration_label.isHidden()

    def test_an_unlabelled_unit_names_its_serial_once(self, window):
        from bitscope.gui.acquisition import InstrumentInfo

        window._on_opened(
            InstrumentInfo(
                "BS001003",
                "/dev/fake",
                widest_window_v=(-5.22, 8.03),
                serial="BSX",
                unit_label="BSX",
            )
        )
        assert window.device_label.text() == "BS001003 \u00b7 BSX on /dev/fake"

    def test_every_panel_waits_for_an_instrument(self, window):
        for panel in (*window.panels, window.generator):
            assert not panel.isEnabled(), f"{type(panel).__name__} was live too early"

    def test_opening_bounds_the_controls_and_enables_them(self, window):
        from bitscope.gui.acquisition import InstrumentInfo

        info = InstrumentInfo("BS001003", "/dev/fake", widest_window_v=(-5.22, 8.03))
        window._on_opened(info)
        assert window.run_button.isEnabled()
        # Bounds, not the selection. Opening tells the panel what the device can
        # reach; it deliberately does not move the window there, since the
        # widest window is the one the converter model reads worst (D-0024).
        assert window.channels.low_v.minimum() == pytest.approx(info.widest_window_v[0])
        assert window.channels.high_v.maximum() == pytest.approx(info.widest_window_v[1])
        assert window.channels.window_v == pytest.approx((-1.0, 4.5))
        assert window.device_label.text() == "BS001003 \u00b7 unidentified on /dev/fake"

    def test_the_settings_are_folded_from_every_panel(self, window):
        window.timebase.samples.setValue(2048)
        window.channels.channel_b.setChecked(True)
        window.trigger.position.setValue(60)
        settings = window.current_settings()
        assert settings.samples == 2048
        assert settings.channels == ("A", "B")
        assert settings.trigger_position == pytest.approx(0.60)

    def test_the_trigger_level_follows_the_input_window(self, window):
        """The two panels that must interact; the window is where they do."""
        window.channels.low_v.setValue(-1.0)
        window.channels.high_v.setValue(2.0)
        window.push_settings()
        assert window.trigger.level_v.maximum() == pytest.approx(2.0)
        assert window.trigger.level_v.minimum() == pytest.approx(-1.0)

    def test_the_trigger_source_cannot_name_an_uncaptured_channel(self, window):
        """The driver rejects it, and a rejection mid-run stops acquisition."""
        window.channels.channel_b.setChecked(True)
        window.push_settings()
        window.trigger.source.setCurrentText("B")
        window.channels.channel_b.setChecked(False)
        window.push_settings()
        assert window.current_settings().trigger == "A"

    def test_a_calibrated_instrument_drops_the_badge(self, window):
        """When the bench session lands, no GUI change is needed."""
        from bitscope.gui.acquisition import InstrumentInfo

        window._on_opened(
            InstrumentInfo(
                "BS001003",
                "/dev/fake",
                widest_window_v=(-5.22, 8.03),
                volts_are_absolute=True,
                seconds_are_absolute=True,
            )
        )
        assert window.calibration_label.text() == ""

    def test_the_status_bar_names_the_unit_and_its_serial(self, window):
        from bitscope.gui.acquisition import InstrumentInfo

        window._on_opened(
            InstrumentInfo(
                "BS001003",
                "/dev/fake",
                widest_window_v=(-5.22, 8.03),
                serial="BSVXIUHK",
                unit_label="unit 1",
            )
        )
        assert window.device_label.text() == "BS001003 \u00b7 unit 1 (BSVXIUHK) on /dev/fake"

    def test_an_uncalibrated_unit_shows_the_badge(self, window):
        from bitscope.gui.acquisition import InstrumentInfo

        window._on_opened(
            InstrumentInfo(
                "BS001003",
                "/dev/fake",
                widest_window_v=(-5.22, 8.03),
                volts_are_absolute=True,
                seconds_are_absolute=False,
            )
        )
        assert window.calibration_label.text() == "uncalibrated unit: typical constants"
        assert not window.calibration_label.isHidden()

    def test_a_calibrated_unit_hides_the_badge(self, window):
        from bitscope.gui.acquisition import InstrumentInfo

        window._on_opened(
            InstrumentInfo(
                "BS001003",
                "/dev/fake",
                widest_window_v=(-5.22, 8.03),
                volts_are_absolute=True,
                seconds_are_absolute=True,
            )
        )
        assert window.calibration_label.isHidden()

    def test_an_ambiguity_error_reaches_the_status_bar_intact(self, window):
        window._on_failed("could not open the instrument: two attached: A (S1), B (S2)")
        assert "A (S1), B (S2)" in window.device_label.text()

    def test_changing_the_timebase_clears_the_views(self, window, qtbot):
        """A trail drawn at one timebase under a live trace at another is wrong.

        Nothing on screen says the ghosts are at a different scale, so they
        read as data. The settings change is the moment the old frames stop
        meaning anything.
        """
        window.view.persistence.persist.setChecked(True)
        for _ in range(3):
            with qtbot.waitSignal(window.view.framePainted, timeout=2000):
                window.view.show_traces(make_traces(channels=("A",)))
        assert window.view.trail.frames > 0

        window.timebase.samples.setValue(4000)
        assert window.view.trail.frames == 0

    def test_changing_the_window_clears_the_views(self, window, qtbot):
        """Changing the input window clears all accumulated trail frames."""
        window.view.persistence.persist.setChecked(True)
        for _ in range(3):
            with qtbot.waitSignal(window.view.framePainted, timeout=2000):
                window.view.show_traces(make_traces(channels=("A",)))
        window.channels.low_v.setValue(-0.75)
        assert window.view.trail.frames == 0

    def test_the_parser_accepts_a_port_and_capture_settings(self):
        args = build_parser().parse_args(["/dev/cu.usbserial-X", "--samples", "2048"])
        assert args.port == "/dev/cu.usbserial-X"
        assert args.samples == 2048

    def test_the_parser_accepts_a_serial(self):
        args = build_parser().parse_args(["--serial", "BSVXIUHK"])
        assert args.serial == "BSVXIUHK"
        assert args.port is None

    def test_the_parser_defaults_to_discovery(self):
        assert build_parser().parse_args([]).port is None


class TestScopePersistenceAndCursors:
    """The scope view's trail and cursor overlay."""

    def test_a_frame_is_every_channel(self, view, qtbot):
        """Depth counts frames; two channels make one frame, not two."""
        view.persistence.persist.setChecked(True)
        view.persistence.depth.setValue(3)
        for _ in range(8):
            with qtbot.waitSignal(view.framePainted, timeout=2000):
                view.show_traces(make_traces(channels=("A", "B")))
        assert view.trail.frames == 3
        assert len(view.trail._items) == 6, "three frames of two channels"

    def test_the_trail_keeps_each_channel_its_own_colour(self, view, qtbot):
        """Each ghost keeps its own channel's colour, not a shared one."""
        view.persistence.persist.setChecked(True)
        for _ in range(3):
            with qtbot.waitSignal(view.framePainted, timeout=2000):
                view.show_traces(make_traces(channels=("A", "B")))
        colours = {item.opts["pen"].color().name() for item in view.trail._items}
        assert len(colours) == 2, f"expected one colour per channel, got {colours}"

    def test_nothing_persists_while_persistence_is_off(self, view, qtbot):
        """With persistence off, no frames accumulate in the trail."""
        for _ in range(4):
            with qtbot.waitSignal(view.framePainted, timeout=2000):
                view.show_traces(make_traces(channels=("A",)))
        assert view.trail.frames == 0

    def test_the_legend_does_not_grow_with_the_trail(self, view, qtbot):
        """Ghost curves must never register a legend entry."""
        view.persistence.persist.setChecked(True)
        with qtbot.waitSignal(view.framePainted, timeout=2000):
            view.show_traces(make_traces(channels=("A", "B")))
        before = len(view.plot.getPlotItem().legend.items)
        for _ in range(10):
            with qtbot.waitSignal(view.framePainted, timeout=2000):
                view.show_traces(make_traces(channels=("A", "B")))
        assert len(view.plot.getPlotItem().legend.items) == before

    def test_the_cursor_readout_is_seconds_and_volts(self, view, qtbot):
        """The readout names the axes' own units."""
        with qtbot.waitSignal(view.framePainted, timeout=2000):
            view.show_traces(make_traces(channels=("A",)))
        view.cursors.x_cursors.setChecked(True)
        view.cursors.y_cursors.setChecked(True)
        text = view.cursors.readout.text()
        assert "s" in text and "V" in text

    def test_the_scope_readout_carries_a_reciprocal(self, view, qtbot):
        """1/delta on a time axis is a frequency, which is the point of it."""
        with qtbot.waitSignal(view.framePainted, timeout=2000):
            view.show_traces(make_traces(channels=("A",)))
        view.cursors.x_cursors.setChecked(True)
        assert "1/Δ" in view.cursors.readout.text()

    def test_clearing_drops_the_trail(self, view, qtbot):
        """Clearing the view discards any accumulated trail."""
        view.persistence.persist.setChecked(True)
        for _ in range(3):
            with qtbot.waitSignal(view.framePainted, timeout=2000):
                view.show_traces(make_traces(channels=("A",)))
        view.clear()
        assert view.trail.frames == 0

    def test_clearing_drops_the_hover_index(self, view, qtbot):
        """Finding 3, final whole-branch review.

        ``clear()`` dropped the curves and the trail but never the overlay's
        search index, so hovering a blank plot kept reporting a sample from
        before the clear.
        """
        with qtbot.waitSignal(view.framePainted, timeout=2000):
            view.show_traces(make_traces(channels=("A",)))
        view.clear()
        assert view.overlay.hover_text(0.0, 0.0) == ""
