"""The spectrum, waterfall and X/Y displays.

Each is handed trace sets and asked what it drew. The transforms themselves are
covered in ``test_analysis.py``; what matters here is the wiring, the states
that are normal rather than exceptional (a channel selected but not captured),
and the things a plot can get quietly wrong.
"""

from __future__ import annotations

import numpy as np
import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyqtgraph")

from bitscope.gui.views import SpectrumView, WaterfallView, XYView
from bitscope.gui.views.spectrum import FLOOR_DB
from bitscope.gui.views.xy import NEEDS_BOTH
from tests.test_gui_views import make_traces

pytestmark = pytest.mark.gui


@pytest.fixture
def spectrum(qtbot):
    """Return a SpectrumView refreshing fast enough for a test to wait on."""
    view = SpectrumView(refresh_hz=60.0)
    qtbot.addWidget(view)
    return view


@pytest.fixture
def waterfall(qtbot):
    """Return a WaterfallView refreshing fast enough for a test to wait on."""
    view = WaterfallView(refresh_hz=60.0)
    qtbot.addWidget(view)
    return view


@pytest.fixture
def xy(qtbot):
    """Return an XYView refreshing fast enough for a test to wait on."""
    view = XYView(refresh_hz=60.0)
    qtbot.addWidget(view)
    return view


def tone(channels=("A",), frequency_hz=1000.0, n=2000, span_s=1e-2):
    """Build a trace set carrying a resolvable tone."""
    return make_traces(channels=channels, n=n, span_s=span_s, frequency_hz=frequency_hz)


def plotted(curve):
    """Return a curve's ``(x, y)`` as arrays.

    pyqtgraph reports a blanked curve as ``(None, None)`` rather than as empty
    arrays, which is worth absorbing here rather than in every assertion.
    """
    x, y = curve.getData()
    empty = np.array([])
    return (empty if x is None else x, empty if y is None else y)


class TestSpectrum:
    """FFT and Welch, on the selected channel."""

    def test_it_plots_the_selected_channel(self, spectrum, qtbot):
        with qtbot.waitSignal(spectrum.framePainted, timeout=2000):
            spectrum.show_traces(tone())
        x, y = plotted(spectrum._curve)
        assert len(x) > 0 and len(y) == len(x)

    def test_the_peak_readout_finds_the_tone(self, spectrum, qtbot):
        with qtbot.waitSignal(spectrum.framePainted, timeout=2000):
            spectrum.show_traces(tone(frequency_hz=2000.0))
        reading = float(spectrum.peak.text().removesuffix(" Hz").replace(",", ""))
        assert reading == pytest.approx(2000.0, rel=0.02)

    def test_dc_is_dropped(self, spectrum, qtbot):
        """Bin zero towers over everything and a log axis cannot place it."""
        spectrum.logarithmic.setChecked(False)  # read frequencies, not exponents
        with qtbot.waitSignal(spectrum.framePainted, timeout=2000):
            spectrum.show_traces(tone())
        x, _y = plotted(spectrum._curve)
        assert x[0] > 0, "the DC bin is still in the data"

    def test_the_frequency_axis_is_readable_in_log_mode(self, spectrum, qtbot):
        """Log axes and SI prefixes do not mix, and pyqtgraph applies both.

        It produced ticks reading 10^-227 and a label of "frequency (e27Hz)",
        which made the whole display unreadable while looking plausible in a
        thumbnail.
        """
        assert spectrum.logarithmic.isChecked()
        axis = spectrum.plot.getPlotItem().getAxis("bottom")
        assert not axis.autoSIPrefix, "an SI prefix is applied to log exponents"
        assert axis.labelUnits == "", "units on a log axis get prefixed"
        with qtbot.waitSignal(spectrum.framePainted, timeout=2000):
            spectrum.show_traces(tone())
        x, _y = plotted(spectrum._curve)
        # Log10 of a few hundred hertz up to Nyquist: single digits, not 1e27.
        assert 0 < x.min() < 10 and 0 < x.max() < 10

    def test_nothing_is_plotted_below_the_floor(self, spectrum, qtbot):
        with qtbot.waitSignal(spectrum.framePainted, timeout=2000):
            spectrum.show_traces(tone())
        _x, y = plotted(spectrum._curve)
        assert y.min() >= FLOOR_DB

    @pytest.mark.parametrize("logarithmic", [True, False])
    def test_the_peak_marker_lands_on_the_curve(self, spectrum, qtbot, logarithmic):
        """In log mode the axis is log10, so a raw frequency is off-screen.

        A marker at x=1000 on an axis running 2 to 5 is not merely misplaced,
        it is invisible --- and the readout beside it would still say the
        right number, so nothing would look wrong.
        """
        spectrum.logarithmic.setChecked(logarithmic)
        with qtbot.waitSignal(spectrum.framePainted, timeout=2000):
            spectrum.show_traces(tone(frequency_hz=1000.0))
        x, _y = plotted(spectrum._curve)
        assert x.min() <= spectrum._marker.value() <= x.max()
        assert spectrum._marker.isVisible()

    def test_toggling_the_scale_moves_the_marker_with_it(self, spectrum, qtbot):
        with qtbot.waitSignal(spectrum.framePainted, timeout=2000):
            spectrum.show_traces(tone(frequency_hz=1000.0))
        spectrum.logarithmic.setChecked(False)
        x, _y = plotted(spectrum._curve)
        assert x.min() <= spectrum._marker.value() <= x.max()

    def test_welch_can_be_selected(self, spectrum, qtbot):
        spectrum.method.setCurrentIndex(1)
        assert spectrum.uses_welch
        with qtbot.waitSignal(spectrum.framePainted, timeout=2000):
            spectrum.show_traces(tone())
        assert len(plotted(spectrum._curve)[0]) > 0

    def test_welch_trades_resolution_for_a_smoother_floor(self, spectrum, qtbot):
        """The reason both are offered rather than one being chosen."""
        with qtbot.waitSignal(spectrum.framePainted, timeout=2000):
            spectrum.show_traces(tone())
        fft_bins = len(plotted(spectrum._curve)[0])
        spectrum.method.setCurrentIndex(1)
        with qtbot.waitSignal(spectrum.framePainted, timeout=2000):
            spectrum.show_traces(tone())
        welch_bins = len(plotted(spectrum._curve)[0])
        assert welch_bins < fft_bins

    def test_selecting_an_uncaptured_channel_says_so_instead_of_going_blank(
        self, spectrum, qtbot
    ):
        """A normal state --- B can be selected before it is enabled."""
        spectrum.channel.setCurrentText("B")
        with qtbot.waitSignal(spectrum.framePainted, timeout=2000):
            spectrum.show_traces(tone(channels=("A",)))
        assert "not captured" in spectrum.peak.text()
        assert len(plotted(spectrum._curve)[0]) == 0

    def test_clearing_blanks_the_curve(self, spectrum, qtbot):
        with qtbot.waitSignal(spectrum.framePainted, timeout=2000):
            spectrum.show_traces(tone())
        spectrum.clear()
        assert len(plotted(spectrum._curve)[0]) == 0
        assert spectrum.peak.text() == "--"


class TestDecadeAxis:
    """Only powers of ten are labelled on the log frequency axis."""

    @staticmethod
    def _axis(spectrum):
        return spectrum.plot.getPlotItem().getAxis("bottom")

    def test_only_decades_carry_labels(self, spectrum):
        axis = self._axis(spectrum)
        (major_spacing, decades), (minor_spacing, minors) = axis.tickValues(2.0, 5.0, 600)
        assert decades == [2.0, 3.0, 4.0, 5.0]
        assert axis.tickStrings(decades, 1, major_spacing) == [
            "10\u00b2",
            "10\u00b3",
            "10\u2074",
            "10\u2075",
        ]
        assert set(axis.tickStrings(minors, 1, minor_spacing)) == {""}

    def test_the_intermediate_ticks_are_still_drawn(self, spectrum):
        """Unlabelled, but present --- they are what makes a log axis legible."""
        _major, (_spacing, minors) = self._axis(spectrum).tickValues(2.0, 3.0, 600)
        assert len(minors) == 8, "expected 2..9 between each pair of decades"

    def test_a_negative_exponent_is_rendered(self, spectrum):
        axis = self._axis(spectrum)
        assert axis.tickStrings([-1.0], 1, 1.0) == ["10\u207b\u00b9"]

    def test_the_spectrum_uses_it(self, spectrum):
        from bitscope.gui.views.axes import DecadeLogAxis

        assert isinstance(self._axis(spectrum), DecadeLogAxis)


class TestWaterfall:
    """Spectra stacked over time."""

    def test_each_capture_adds_a_row(self, waterfall, qtbot):
        for _ in range(3):
            with qtbot.waitSignal(waterfall.framePainted, timeout=2000):
                waterfall.show_traces(tone())
        assert waterfall.rows == 3

    def test_history_is_bounded_by_the_depth(self, waterfall, qtbot):
        waterfall.depth.setValue(20)
        for _ in range(25):
            with qtbot.waitSignal(waterfall.framePainted, timeout=2000):
                waterfall.show_traces(tone())
        assert waterfall.rows == 20, "the buffer should roll, not grow"

    def test_a_changed_frequency_axis_restarts_the_buffer(self, waterfall, qtbot):
        """Rows describing different frequencies must not be stacked.

        A capture with a different sample count has a different axis; keeping
        the old rows would misalign every one of them against the new scale.
        """
        with qtbot.waitSignal(waterfall.framePainted, timeout=2000):
            waterfall.show_traces(tone(n=2000))
        with qtbot.waitSignal(waterfall.framePainted, timeout=2000):
            waterfall.show_traces(tone(n=1000))
        assert waterfall.rows == 1

    def test_changing_channel_discards_the_history(self, waterfall, qtbot):
        with qtbot.waitSignal(waterfall.framePainted, timeout=2000):
            waterfall.show_traces(tone(channels=("A", "B")))
        waterfall.channel.setCurrentText("B")
        assert waterfall.rows == 0, "rows from two channels are not one picture"

    def test_changing_depth_discards_the_history(self, waterfall, qtbot):
        with qtbot.waitSignal(waterfall.framePainted, timeout=2000):
            waterfall.show_traces(tone())
        waterfall.depth.setValue(500)
        assert waterfall.rows == 0

    def test_an_uncaptured_channel_adds_nothing(self, waterfall, qtbot):
        waterfall.channel.setCurrentText("B")
        with qtbot.waitSignal(waterfall.framePainted, timeout=2000):
            waterfall.show_traces(tone(channels=("A",)))
        assert waterfall.rows == 0

    def test_the_newest_capture_is_the_top_row(self, waterfall, qtbot):
        """The newest capture must sit at zero, where "captures ago" starts.

        The buffer stores the newest *last* with unfilled rows at the top, so
        the image has to be flipped. Getting this backwards shows history
        running the wrong way while looking entirely plausible.
        """
        for frequency in (1000.0, 5000.0):
            with qtbot.waitSignal(waterfall.framePainted, timeout=2000):
                waterfall.show_traces(tone(frequency_hz=frequency))
        image = waterfall.image.image  # what is actually on screen, (bins, rows)
        newest, previous = image[:, 0], image[:, 1]
        assert np.argmax(newest) > np.argmax(previous), (
            "the top row is not the most recent capture"
        )

    def test_only_the_filled_rows_are_shown(self, waterfall, qtbot):
        """The buffer is always `depth` rows; the empty ones must not be drawn."""
        waterfall.depth.setValue(200)
        for _ in range(4):
            with qtbot.waitSignal(waterfall.framePainted, timeout=2000):
                waterfall.show_traces(tone())
        _x, y = waterfall.plot.getPlotItem().getViewBox().viewRange()
        assert y == pytest.approx([0.0, 4.0]), f"showing {y}, not the 4 filled rows"

    def test_the_span_control_limits_the_frequency_axis(self, waterfall, qtbot):
        """A few-kHz tone in a 300 kHz Nyquist is one pixel wide at full span."""
        waterfall.span.setCurrentText("5 kHz")
        with qtbot.waitSignal(waterfall.framePainted, timeout=2000):
            waterfall.show_traces(tone())
        x, _y = waterfall.plot.getPlotItem().getViewBox().viewRange()
        assert x == pytest.approx([0.0, 5000.0])

    def test_a_span_wider_than_nyquist_is_clamped(self, waterfall, qtbot):
        waterfall.span.setCurrentText("100 kHz")
        with qtbot.waitSignal(waterfall.framePainted, timeout=2000):
            # 2000 samples over 10 ms is 200 kSa/s, so Nyquist is 100 kHz --
            # ask for more than the data has and it should stop at the data.
            waterfall.show_traces(tone(n=2000, span_s=1e-2))
        x, _y = waterfall.plot.getPlotItem().getViewBox().viewRange()
        assert x[1] <= 100e3 + 1

    def test_the_detail_control_multiplies_the_plotted_bins(self, waterfall, qtbot):
        """Zero-padding: more points, same resolution, a legible image."""
        waterfall.detail.setCurrentText("1x")
        with qtbot.waitSignal(waterfall.framePainted, timeout=2000):
            waterfall.show_traces(tone())
        plain = waterfall.image.image.shape[0]
        waterfall.detail.setCurrentText("4x")
        with qtbot.waitSignal(waterfall.framePainted, timeout=2000):
            waterfall.show_traces(tone())
        padded = waterfall.image.image.shape[0]
        assert padded == pytest.approx(4 * plain, rel=0.01)

    def test_changing_detail_discards_the_history(self, waterfall, qtbot):
        """The frequency axis changes length, so the stored rows no longer fit."""
        with qtbot.waitSignal(waterfall.framePainted, timeout=2000):
            waterfall.show_traces(tone())
        waterfall.detail.setCurrentText("8x")
        assert waterfall.rows == 0

    def test_clearing_empties_it(self, waterfall, qtbot):
        with qtbot.waitSignal(waterfall.framePainted, timeout=2000):
            waterfall.show_traces(tone())
        waterfall.clear()
        assert waterfall.rows == 0


class TestXY:
    """Channel A against channel B."""

    def test_it_plots_a_against_b(self, xy, qtbot):
        traces = tone(channels=("A", "B"))
        with qtbot.waitSignal(xy.framePainted, timeout=2000):
            xy.show_traces(traces)
        x, y = plotted(xy._curve)
        assert np.allclose(x, traces["B"].volts)
        assert np.allclose(y, traces["A"].volts)
        assert xy.status.text() == ""

    def test_one_channel_explains_itself_rather_than_going_blank(self, xy, qtbot):
        with qtbot.waitSignal(xy.framePainted, timeout=2000):
            xy.show_traces(tone(channels=("A",)))
        assert xy.status.text() == NEEDS_BOTH
        assert len(plotted(xy._curve)[0]) == 0

    def test_recovering_both_channels_clears_the_message(self, xy, qtbot):
        with qtbot.waitSignal(xy.framePainted, timeout=2000):
            xy.show_traces(tone(channels=("A",)))
        with qtbot.waitSignal(xy.framePainted, timeout=2000):
            xy.show_traces(tone(channels=("A", "B")))
        assert xy.status.text() == ""
        assert len(plotted(xy._curve)[0]) > 0

    def test_persistence_keeps_previous_figures(self, xy, qtbot):
        xy.persist.setChecked(True)
        for _ in range(4):
            with qtbot.waitSignal(xy.framePainted, timeout=2000):
                xy.show_traces(tone(channels=("A", "B")))
        assert len(xy._ghosts) == 3, "each new figure should demote the last"

    def test_the_persistence_trail_is_bounded(self, xy, qtbot):
        xy.persist.setChecked(True)
        for _ in range(XYView.GHOSTS + 10):
            with qtbot.waitSignal(xy.framePainted, timeout=2000):
                xy.show_traces(tone(channels=("A", "B")))
        assert len(xy._ghosts) == XYView.GHOSTS

    def test_turning_persistence_off_drops_the_trail(self, xy, qtbot):
        xy.persist.setChecked(True)
        for _ in range(3):
            with qtbot.waitSignal(xy.framePainted, timeout=2000):
                xy.show_traces(tone(channels=("A", "B")))
        xy.persist.setChecked(False)
        assert xy._ghosts == []

    def test_the_aspect_ratio_is_locked_by_default(self, xy):
        """An unlocked aspect turns every ellipse into the window's shape."""
        assert xy.square.isChecked()
        assert xy.plot.getPlotItem().getViewBox().state["aspectLocked"] == 1.0

    def test_the_aspect_lock_can_be_released(self, xy):
        xy.square.setChecked(False)
        assert xy.plot.getPlotItem().getViewBox().state["aspectLocked"] is False


class TestThrottlingIsShared:
    """Every view drops frames the same way; the base class owns it."""

    @pytest.mark.parametrize("view_name", ["spectrum", "waterfall", "xy"])
    def test_traces_arriving_faster_than_the_refresh_are_dropped(
        self, request, view_name, qtbot
    ):
        view = request.getfixturevalue(view_name)
        for _ in range(10):
            view.show_traces(tone(channels=("A", "B")))
        assert view.dropped == 9
        with qtbot.waitSignal(view.framePainted, timeout=2000):
            pass
        assert view.painted == 1

    @pytest.mark.parametrize("view_class", [SpectrumView, WaterfallView, XYView])
    def test_a_nonpositive_refresh_is_refused(self, view_class):
        with pytest.raises(ValueError, match="must be positive"):
            view_class(refresh_hz=0)
