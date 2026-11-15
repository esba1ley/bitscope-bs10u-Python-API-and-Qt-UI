"""Two draggable cursors per axis, their deltas, and the hover snap."""

from __future__ import annotations

import math

import numpy as np
import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyqtgraph")

import pyqtgraph as pg

from bitscope.gui.views.cursors import CursorOverlay

pytestmark = pytest.mark.gui


@pytest.fixture
def plot(qtbot):
    widget = pg.PlotWidget()
    qtbot.addWidget(widget)
    widget.setXRange(0.0, 1.0, padding=0)
    widget.setYRange(0.0, 10.0, padding=0)
    return widget


@pytest.fixture
def overlay(plot):
    return CursorOverlay(plot.getPlotItem(), x_unit="s", y_unit="V")


class TestEnabling:
    """Each axis's cursor pair shows, hides and toggles independently."""

    def test_cursors_start_hidden(self, overlay):
        assert not any(line.isVisible() for line in overlay._lines.values())

    def test_enabling_x_shows_only_the_vertical_pair(self, overlay):
        overlay.set_enabled(x=True)
        assert overlay._lines["x1"].isVisible() and overlay._lines["x2"].isVisible()
        assert not overlay._lines["y1"].isVisible()

    def test_each_axis_toggles_independently(self, overlay):
        overlay.set_enabled(x=True, y=True)
        overlay.set_enabled(x=False)
        assert not overlay._lines["x1"].isVisible()
        assert overlay._lines["y1"].isVisible(), "y must be unaffected"

    def test_the_pair_lands_apart_and_on_screen(self, overlay):
        """Two cursors on top of each other look like one and measure nothing."""
        overlay.set_enabled(x=True)
        first, second = overlay.positions()["x"]
        assert first != second
        assert 0.0 <= first <= 1.0 and 0.0 <= second <= 1.0


class TestReadout:
    """The readout text names both cursors and their delta."""

    def test_it_reports_both_cursors_and_the_delta(self, overlay):
        overlay.set_enabled(x=True)
        overlay.set_positions(x=(0.25, 0.75))
        assert "250.0 ms" in overlay.readout()
        assert "750.0 ms" in overlay.readout()
        assert "Δ 500.0 ms" in overlay.readout()

    def test_a_disabled_axis_is_absent_from_the_readout(self, overlay):
        overlay.set_enabled(x=True, y=False)
        assert not overlay.readout().startswith("Y")
        assert "V" not in overlay.readout()

    def test_moving_a_cursor_emits_the_new_readout(self, overlay, qtbot):
        overlay.set_enabled(x=True)
        with qtbot.waitSignal(overlay.readoutChanged, timeout=1000):
            overlay.set_positions(x=(0.1, 0.4))

    def test_the_reciprocal_appears_only_when_asked_for(self, plot):
        without = CursorOverlay(plot.getPlotItem(), x_unit="s", y_unit="V")
        without.set_enabled(x=True)
        without.set_positions(x=(0.2, 0.7))
        assert "1/Δ" not in without.readout()

        with_it = CursorOverlay(plot.getPlotItem(), x_unit="s", y_unit="V", reciprocal=True)
        with_it.set_enabled(x=True)
        with_it.set_positions(x=(0.2, 0.7))
        assert "1/Δ 2.000 Hz" in with_it.readout()


class TestLogTransform:
    """pyqtgraph log mode transforms the DATA, so positions need converting.

    JOURNAL C-18. Without this a cursor over a 3 kHz peak reports 3.5 Hz.

    These drive the transform through :meth:`CursorOverlay.retarget` rather
    than the removed ``set_transform`` (Finding 4, final review): no cursor
    position is held at the point the transform is set in any of these
    cases, so the two are equivalent here, and ``retarget`` is the one
    production code actually uses.
    """

    def test_positions_are_reported_in_data_units_under_a_transform(self, plot):
        overlay = CursorOverlay(plot.getPlotItem(), x_unit="Hz", y_unit="dB")
        overlay.retarget(
            to_plot=lambda hz: float(np.log10(hz)),
            from_plot=lambda decades: float(10.0**decades),
        )
        overlay.set_enabled(x=True)
        overlay.set_positions(x=(1000.0, 3000.0))

        # Stored on the line in plot coordinates ...
        assert overlay._lines["x1"].value() == pytest.approx(3.0)
        # ... and reported back in hertz.
        first, second = overlay.positions()["x"]
        assert first == pytest.approx(1000.0)
        assert second == pytest.approx(3000.0)
        assert "3.000 kHz" in overlay.readout()

    def test_without_a_transform_positions_pass_straight_through(self, overlay):
        overlay.set_enabled(x=True)
        overlay.set_positions(x=(0.25, 0.75))
        assert overlay._lines["x1"].value() == pytest.approx(0.25)


class TestHover:
    """The hover text describes the sample nearest the pointer."""

    def test_it_reports_the_nearest_sample(self, overlay):
        xs = np.linspace(0.0, 1.0, 11)
        overlay.set_curves([("CHA", xs, xs * 10.0)])
        assert overlay.hover_text(0.52, 5.1) == "CHA   500.0 ms   5.000 V"

    def test_with_no_curves_there_is_nothing_to_report(self, overlay):
        overlay.set_curves([])
        assert overlay.hover_text(0.5, 5.0) == ""

    def test_the_hover_reports_hertz_under_a_log_transform(self, plot):
        """The pointer arrives in plot coordinates and must be converted back."""
        overlay = CursorOverlay(plot.getPlotItem(), x_unit="Hz", y_unit="dB")
        overlay.retarget(
            to_plot=lambda hz: float(np.log10(hz)),
            from_plot=lambda decades: float(10.0**decades),
        )
        frequencies = np.array([100.0, 1000.0, 10000.0])
        overlay.set_curves([("CHA", frequencies, np.array([-10.0, 0.0, -20.0]))])
        # Pointer at log10 = 3.01, i.e. just above 1 kHz.
        assert "1.000 kHz" in overlay.hover_text(3.01, -0.5)

    def test_retargeting_after_curves_rebuilds_the_search_index(self, plot):
        """The spectrum view sets curves, then toggles log mode on later."""
        overlay = CursorOverlay(plot.getPlotItem(), x_unit="Hz", y_unit="dB")
        frequencies = np.array([100.0, 1000.0, 10000.0])
        overlay.set_curves([("CHA", frequencies, np.array([-10.0, 0.0, -20.0]))])
        overlay.retarget(
            to_plot=lambda hz: float(np.log10(hz)),
            from_plot=lambda decades: float(10.0**decades),
        )
        assert "1.000 kHz" in overlay.hover_text(3.01, -0.5)


class TestHoverPlotSpaceSearch:
    """The hover search runs in plot coordinates, not raw data coordinates.

    JOURNAL C-18. Under a log transform ``viewRange()`` reports decades while
    the curves are in hertz; measuring distance with hertz-domain dx against
    a decades-per-pixel scale silently picks the wrong bin, even when the
    pointer sits right next to the correct one on screen.
    """

    def test_it_picks_the_bin_under_the_pointer_not_the_hertz_nearest_one(self, plot):
        overlay = CursorOverlay(plot.getPlotItem(), x_unit="Hz", y_unit="dB")
        overlay.retarget(
            to_plot=lambda hz: float(np.log10(hz)),
            from_plot=lambda decades: float(10.0**decades),
        )
        # A 1..5 decade spectrum (10 Hz .. 100 kHz) over the widget's default
        # (unshown) geometry, matching a bench measurement of this exact bug.
        plot.setXRange(1.0, 5.0, padding=0)
        plot.setYRange(-90.0, 10.0, padding=0)
        overlay.set_curves([("CHA", np.array([10.0, 20.0]), np.array([-80.0, 0.0]))])

        # Dead centre between the two bins on a log axis (their geometric
        # mean), and at -2 dB -- visually right beside the 20 Hz / 0 dB peak.
        pointer_plot_x = math.log10(math.sqrt(10.0 * 20.0))
        text = overlay.hover_text(pointer_plot_x, -2.0)

        assert "20.00 Hz" in text
        assert "0.000 dB" in text


class TestPositionsSurviveHiding:
    """Hiding an axis's cursors must not move them (Finding 2)."""

    def test_toggling_visibility_leaves_positions_alone(self, overlay):
        overlay.set_enabled(x=True)
        overlay.set_positions(x=(0.42, 0.58))
        overlay.set_enabled(x=False)
        overlay.set_enabled(x=True)
        assert overlay.positions()["x"] == pytest.approx((0.42, 0.58))


class TestNoSnap:
    """Cursors are the operator's instrument and never snap to a sample."""

    def test_a_position_between_samples_is_not_rounded_to_the_grid(self, overlay):
        overlay.set_curves([("CHA", np.linspace(0.0, 1.0, 11), np.zeros(11))])
        overlay.set_enabled(x=True)
        overlay.set_positions(x=(0.23, 0.77))
        assert overlay.positions()["x"] == pytest.approx((0.23, 0.77))


class TestRetarget:
    """Swapping the transform must not pass through an inconsistent state.

    Fix round 1, finding 1: ``set_transform`` followed separately by
    ``set_positions`` left the transform saying "decades" while the lines
    still held hertz for the duration between the two calls. A
    ``sigPositionChanged`` arriving in that window read a raw hertz value
    through ``10**decades`` and overflowed a float. Qt swallows an exception
    raised inside a signal handler, which is how this got past every test
    that merely toggled the scale and checked the end state.
    """

    def test_the_cursors_move_with_the_new_transform(self, overlay):
        overlay.set_enabled(x=True)
        overlay.set_positions(x=(0.2, 0.7))
        overlay.retarget(to_plot=lambda v: v * 2.0, from_plot=lambda v: v / 2.0)
        assert overlay.positions()["x"] == pytest.approx((0.2, 0.7))
        assert overlay._lines["x1"].value() == pytest.approx(0.4)

    def test_only_one_readout_is_emitted_for_the_whole_swap(self, overlay):
        overlay.set_enabled(x=True)
        overlay.set_positions(x=(0.2, 0.7))
        emitted = []
        overlay.readoutChanged.connect(emitted.append)
        overlay.retarget(to_plot=lambda v: v * 2.0, from_plot=lambda v: v / 2.0)
        assert len(emitted) == 1

    def test_a_transform_that_would_overflow_mid_swap_raises_nothing(self, overlay):
        """The exact shape of the original bug: hertz read through decades."""
        overlay.set_enabled(x=True)
        overlay.set_positions(x=(200.0, 2000.0))
        overlay.retarget(
            to_plot=lambda hz: float(np.log10(hz)) if hz > 0 else 0.0,
            from_plot=lambda decades: float(10.0**decades),
        )
        assert overlay.positions()["x"] == pytest.approx((200.0, 2000.0))


class TestPositionsSurviveOverflow:
    """A dragged cursor can hold a plot value the transform cannot invert."""

    def test_positions_does_not_raise_on_an_extreme_plot_value(self, overlay):
        """``10**2000`` overflows a float; the readout must not raise for it."""
        overlay.retarget(
            to_plot=lambda hz: float(np.log10(hz)) if hz > 0 else 0.0,
            from_plot=lambda decades: float(10.0**decades),
        )
        overlay.set_enabled(x=True)
        overlay._lines["x2"].setPos(2000.0)
        _first, second = overlay.positions()["x"]
        assert math.isinf(second) and second > 0


class TestPrefixedAxes:
    """An axis can opt out of the SI prefix (Finding 2, final review)."""

    def test_an_unprefixed_axis_has_no_prefix_in_the_readout(self, plot):
        overlay = CursorOverlay(plot.getPlotItem(), x_unit="Hz", y_unit="dB", y_prefixed=False)
        overlay.set_enabled(y=True)
        overlay.set_positions(y=(-0.9, -0.4))
        text = overlay.readout()
        assert "mdB" not in text
        assert "-0.900 dB" in text and "-0.400 dB" in text

    def test_an_unprefixed_axis_has_no_prefix_on_hover(self, plot):
        overlay = CursorOverlay(plot.getPlotItem(), x_unit="Hz", y_unit="dB", y_prefixed=False)
        overlay.set_curves([("CHA", np.array([100.0, 200.0]), np.array([-0.9, -0.4]))])
        assert "mdB" not in overlay.hover_text(150.0, -0.6)

    def test_prefixed_is_the_default(self, overlay):
        overlay.set_enabled(y=True)
        overlay.set_positions(y=(0.000412, 3.298))
        assert "412.0 µV" in overlay.readout()


class TestStrandedCursors:
    """A pair placed under a stale view range must not be lost (Finding 6).

    ``ScopeView`` sets no initial range: a pair ticked on before the first
    capture is placed at 1/3 and 2/3 of whatever default range pyqtgraph
    happens to hold, and a real capture then auto-ranges the view to the
    data --- stranding both lines off screen with no recovery but a manual
    zoom.
    """

    def test_a_pair_entirely_off_screen_is_re_placed(self, overlay, plot):
        overlay.set_enabled(x=True)
        first, second = overlay.positions()["x"]
        assert (first, second) == pytest.approx((1.0 / 3.0, 2.0 / 3.0))

        # The equivalent of a 2 ms capture auto-ranging a view that used to
        # run 0..1: both held positions are now far outside the new range.
        # setXRange is only a way to get a deterministic range here --- it
        # also switches auto-range off, which is the signal for an operator's
        # zoom, so it is switched back on to leave the state a real
        # auto-range would.
        plot.setXRange(0.0, 0.002, padding=0)
        plot.getPlotItem().getViewBox().enableAutoRange(x=True)
        overlay.set_curves([("CHA", np.array([0.0, 0.001, 0.002]), np.array([0.0, 1.0, 0.0]))])

        first, second = overlay.positions()["x"]
        assert 0.0 <= first <= 0.002
        assert 0.0 <= second <= 0.002
        assert first != second

    def test_a_pair_partly_on_screen_is_left_alone(self, overlay, plot):
        overlay.set_enabled(x=True)
        overlay.set_positions(x=(0.1, 0.9))
        plot.setXRange(0.5, 1.5, padding=0)  # 0.9 is still inside
        # Auto-range back on, so this tests the overlap rule rather than
        # passing for the same reason the deliberate-zoom test does.
        plot.getPlotItem().getViewBox().enableAutoRange(x=True)
        overlay.set_curves([("CHA", np.array([0.5, 1.0]), np.array([0.0, 1.0]))])
        assert overlay.positions()["x"] == pytest.approx((0.1, 0.9))

    def test_a_disabled_axis_is_not_restranded(self, overlay, plot):
        """Nothing to re-place if the axis was never shown."""
        plot.setXRange(0.0, 0.002, padding=0)
        overlay.set_curves([("CHA", np.array([0.0, 0.002]), np.array([0.0, 1.0]))])
        assert "x" not in overlay.positions()

    def test_a_pair_bracketing_the_view_is_re_placed(self, overlay, plot):
        """Neither line visible counts as stranded, even on opposite sides.

        This is what a real ``ScopeView`` produces: a pair ticked on before
        any data sits at 1/3 and 2/3 of a +/-0.5 default range, and the first
        capture shrinks the view to microseconds *between* them. Both lines
        are then off screen and unreachable, but neither is on the same side
        of the view as the other, so a test for "entirely to one side" misses
        it. Found by driving the real view rather than this fixture.
        """
        overlay.set_enabled(x=True)
        overlay.set_positions(x=(-0.5, 0.5))
        plot.setXRange(-0.001, 0.001, padding=0)
        plot.getPlotItem().getViewBox().enableAutoRange(x=True)

        overlay.set_curves([("CHA", np.array([-0.001, 0.001]), np.array([0.0, 1.0]))])
        first, second = overlay.positions()["x"]
        assert -0.001 <= first <= 0.001
        assert -0.001 <= second <= 0.001

    def test_a_deliberate_zoom_does_not_move_a_parked_cursor(self, overlay, plot):
        """A cursor the operator put somewhere stays there, even off screen.

        Re-placing a stranded pair is a recovery from the view moving by
        itself. A zoom the operator performed is not that: they may have
        parked a cursor as a reference and zoomed elsewhere to look at
        something, and snapping it back on the next capture would undo a
        deliberate act. It is the same rule that makes the drag cursors
        refuse to snap to samples --- they go exactly where they are put.

        pyqtgraph turns auto-range off for an axis the user has zoomed, which
        is what tells the two cases apart.
        """
        overlay.set_enabled(x=True)
        overlay.set_positions(x=(0.1, 0.2))
        # A manual zoom well clear of both lines. setXRange disables
        # auto-range on x, which is exactly the signal that this was the
        # operator's doing rather than the view re-ranging itself.
        plot.setXRange(0.5, 0.9, padding=0)
        assert not plot.getPlotItem().getViewBox().autoRangeEnabled()[0]

        overlay.set_curves([("CHA", np.array([0.5, 0.9]), np.array([0.0, 1.0]))])
        assert overlay.positions()["x"] == pytest.approx((0.1, 0.2))

    def test_an_auto_ranged_axis_still_restrands(self, overlay, plot):
        """The recovery still works when the view moved on its own."""
        overlay.set_enabled(x=True)
        overlay.set_positions(x=(0.1, 0.2))
        plot.setXRange(0.5, 0.9, padding=0)
        # Put the axis back under auto-range, which is the state a capture
        # that re-ranged the view would leave it in.
        plot.getPlotItem().getViewBox().enableAutoRange(x=True)

        overlay.set_curves([("CHA", np.array([0.5, 0.9]), np.array([0.0, 1.0]))])
        first, second = overlay.positions()["x"]
        assert 0.5 <= first <= 0.9 and 0.5 <= second <= 0.9


class TestHoverDegenerateView:
    """A collapsed view range must not raise (Finding 4)."""

    def test_zero_width_x_range_returns_empty_string(self, overlay, plot, monkeypatch):
        view = plot.getPlotItem().getViewBox()
        monkeypatch.setattr(view, "viewRange", lambda: ([0.5, 0.5], [0.0, 10.0]))
        overlay.set_curves([("CHA", np.array([0.5]), np.array([1.0]))])
        assert overlay.hover_text(0.5, 1.0) == ""
