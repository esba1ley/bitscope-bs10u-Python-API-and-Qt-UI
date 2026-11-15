"""The spectrum, waterfall and X/Y displays.

Each is handed trace sets and asked what it drew. The transforms themselves are
covered in ``test_analysis.py``; what matters here is the wiring, the states
that are normal rather than exceptional (a channel selected but not captured),
and the things a plot can get quietly wrong.
"""

from __future__ import annotations

import math
import sys
from dataclasses import replace

import numpy as np
import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyqtgraph")

from PySide6.QtCore import QPointF

from bitscope.gui.views import SpectrumView, WaterfallView, XYView
from bitscope.gui.views.spectrum import FLOOR_DB
from bitscope.gui.views.waterfall import LOG_COLUMNS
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


def split_tone(loud_hz=800.0, quiet_hz=3200.0, n=4000, span_s=2e-2):
    """Build a shot-mode record: a different, louder tone before the trigger.

    Shot modes acquire the pre-trigger region at a fixed rate whatever rate was
    asked for, so only the post-trigger part is evenly spaced and only that part
    may be transformed. The pre-trigger tone here is deliberately the louder, so
    anything analysing the whole record reports *its* frequency instead of the
    right one. See JOURNAL C-30.
    """
    traces = make_traces(channels=("A",), n=n, span_s=span_s, frequency_hz=quiet_hz)
    trace = traces["A"]
    split = n // 2
    rate = trace.sample_rate_hz
    seconds = np.arange(n) / rate
    volts = 1.65 + 0.4 * np.sin(2 * np.pi * quiet_hz * seconds)
    volts[:split] = 1.65 + 1.6 * np.sin(2 * np.pi * loud_hz * seconds[:split])
    object.__setattr__(trace, "volts", volts)
    object.__setattr__(trace, "trigger_index", split)
    object.__setattr__(trace, "pre_trigger_sample_rate_hz", rate / 2)
    return traces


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

    def test_it_transforms_only_the_evenly_sampled_part(self, spectrum, qtbot):
        """A shot-mode record has two sample rates; an FFT of it is meaningless.

        The post-trigger region is evenly spaced on its own, so that is what
        gets transformed. Here the pre-trigger tone is four times the amplitude,
        so reading the whole record would report 800 Hz rather than 3200.
        """
        with qtbot.waitSignal(spectrum.framePainted, timeout=2000):
            spectrum.show_traces(split_tone())
        reading = float(spectrum.peak.text().removesuffix(" Hz").replace(",", ""))
        assert reading == pytest.approx(3200.0, rel=0.05)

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

    def test_the_range_control_bounds_the_axis_in_log_mode(self, spectrum, qtbot):
        """The axis works in log10, so the bounds have to be converted."""
        spectrum.frequency_range.low.setValue(100.0)
        spectrum.frequency_range.high.setValue(10_000.0)
        with qtbot.waitSignal(spectrum.framePainted, timeout=2000):
            spectrum.show_traces(tone())
        x, _y = spectrum.plot.getPlotItem().getViewBox().viewRange()
        assert x == pytest.approx([2.0, 4.0], abs=0.01)

    def test_the_range_control_bounds_the_axis_in_linear_mode(self, spectrum, qtbot):
        spectrum.logarithmic.setChecked(False)
        spectrum.frequency_range.low.setValue(100.0)
        spectrum.frequency_range.high.setValue(10_000.0)
        with qtbot.waitSignal(spectrum.framePainted, timeout=2000):
            spectrum.show_traces(tone())
        x, _y = spectrum.plot.getPlotItem().getViewBox().viewRange()
        assert x == pytest.approx([100.0, 10_000.0], rel=0.01)

    def test_toggling_the_scale_keeps_the_same_band_on_screen(self, spectrum, qtbot):
        """The range is in hertz; only the coordinates change."""
        spectrum.frequency_range.low.setValue(100.0)
        spectrum.frequency_range.high.setValue(10_000.0)
        with qtbot.waitSignal(spectrum.framePainted, timeout=2000):
            spectrum.show_traces(tone())
        spectrum.logarithmic.setChecked(False)
        x, _y = spectrum.plot.getPlotItem().getViewBox().viewRange()
        assert x == pytest.approx([100.0, 10_000.0], rel=0.01)

    def test_the_cursor_readout_is_in_hertz_in_log_mode(self, spectrum, qtbot):
        """The log axis transforms the data, not just the ticks (JOURNAL C-18).

        Without the conversion a cursor over a 3 kHz peak reports 3.5 Hz,
        which is the log10 of the frequency wearing the frequency's unit.
        """
        spectrum.logarithmic.setChecked(True)
        with qtbot.waitSignal(spectrum.framePainted, timeout=2000):
            spectrum.show_traces(tone(channels=("A",), frequency_hz=3000.0))
        spectrum.overlay.set_enabled(x=True)
        spectrum.overlay.set_positions(x=(1000.0, 3000.0))
        text = spectrum.cursors.readout.text()
        assert "3.000 kHz" in text, text
        assert "3.477" not in text, "reported log10(Hz) as though it were Hz"

    def test_the_cursor_readout_is_in_hertz_in_linear_mode(self, spectrum, qtbot):
        """Linear mode needs no conversion, but the readout must still agree."""
        spectrum.logarithmic.setChecked(False)
        with qtbot.waitSignal(spectrum.framePainted, timeout=2000):
            spectrum.show_traces(tone(channels=("A",), frequency_hz=3000.0))
        spectrum.overlay.set_enabled(x=True)
        spectrum.overlay.set_positions(x=(1000.0, 3000.0))
        assert "3.000 kHz" in spectrum.cursors.readout.text()

    def test_cursors_survive_a_scale_toggle(self, spectrum, qtbot):
        """Toggling log must move the lines, not strand them off screen."""
        with qtbot.waitSignal(spectrum.framePainted, timeout=2000):
            spectrum.show_traces(tone(channels=("A",), frequency_hz=3000.0))
        spectrum.overlay.set_enabled(x=True)
        spectrum.overlay.set_positions(x=(1000.0, 3000.0))
        spectrum.logarithmic.setChecked(not spectrum.logarithmic.isChecked())
        first, second = spectrum.overlay.positions()["x"]
        assert first == pytest.approx(1000.0)
        assert second == pytest.approx(3000.0)

    def test_changing_the_channel_drops_the_trail(self, spectrum, qtbot):
        """A PSD of B behind an FFT of A is meaningless."""
        spectrum.persistence.persist.setChecked(True)
        for _ in range(3):
            with qtbot.waitSignal(spectrum.framePainted, timeout=2000):
                spectrum.show_traces(tone(channels=("A", "B")))
        spectrum.channel.setCurrentText("B")
        assert spectrum.trail.frames == 0

    def test_changing_the_method_drops_the_trail(self, spectrum, qtbot):
        """A Welch PSD behind an FFT of the same channel is meaningless too."""
        spectrum.persistence.persist.setChecked(True)
        for _ in range(3):
            with qtbot.waitSignal(spectrum.framePainted, timeout=2000):
                spectrum.show_traces(tone(channels=("A",)))
        spectrum.method.setCurrentIndex(1)
        assert spectrum.trail.frames == 0

    def test_ghosts_are_not_log_transformed_twice(self, spectrum, qtbot):
        """Finding 1, final whole-branch review.

        ``PlotDataItem.getData()`` returns the DISPLAY dataset, already
        ``log10(f)`` in log mode (the default here). Pushing that onto the
        trail and letting ``PlotItem.addItem`` apply the plot's log mode a
        second time collapsed every ghost into the low-frequency corner --- a
        ghost at 2 Hz where the live curve sat at 100 Hz. The three trail
        tests that existed before this one asserted only ``trail.frames``,
        which is why it got through; this one checks where the ghost actually
        is.
        """
        assert spectrum.logarithmic.isChecked()
        spectrum.persistence.persist.setChecked(True)
        for _ in range(2):
            with qtbot.waitSignal(spectrum.framePainted, timeout=2000):
                spectrum.show_traces(tone(channels=("A",), frequency_hz=1000.0))
        assert spectrum.trail.frames == 1
        live_x, _live_y = plotted(spectrum._curve)
        ghost_x, ghost_y = spectrum.trail._items[0].getData()
        assert ghost_x == pytest.approx(live_x), "the ghost is at a different scale"
        assert ghost_y == pytest.approx(_live_y)

    def test_the_spectrum_readout_has_no_reciprocal(self, spectrum, qtbot):
        """1/delta on a frequency axis is a time, and not one worth showing."""
        with qtbot.waitSignal(spectrum.framePainted, timeout=2000):
            spectrum.show_traces(tone(channels=("A",)))
        spectrum.cursors.x_cursors.setChecked(True)
        assert "1/Δ" not in spectrum.cursors.readout.text()

    def test_toggling_the_scale_repeatedly_with_cursors_raises_nothing(self, spectrum, qtbot):
        """Fix round 1, finding 1.

        Qt swallows an exception raised inside a signal handler rather than
        propagating it, so a plain toggle --- checking only the end state ---
        passed even while an `OverflowError` fired on every transition. An
        excepthook installed for the duration of the toggles catches what Qt
        would otherwise silently discard to stderr.
        """
        with qtbot.waitSignal(spectrum.framePainted, timeout=2000):
            spectrum.show_traces(tone(channels=("A",), frequency_hz=2000.0))
        spectrum.overlay.set_enabled(x=True)
        spectrum.overlay.set_positions(x=(200.0, 2000.0))

        caught = []
        previous = sys.excepthook
        sys.excepthook = lambda *args: caught.append(args)
        try:
            spectrum.logarithmic.setChecked(False)  # log -> linear
            spectrum.logarithmic.setChecked(True)  # linear -> log, the crash site
        finally:
            sys.excepthook = previous

        assert caught == [], f"an exception escaped a signal handler: {caught}"
        first, second = spectrum.overlay.positions()["x"]
        assert first == pytest.approx(200.0)
        assert second == pytest.approx(2000.0)

    def test_clearing_blanks_the_curve(self, spectrum, qtbot):
        with qtbot.waitSignal(spectrum.framePainted, timeout=2000):
            spectrum.show_traces(tone())
        spectrum.clear()
        assert len(plotted(spectrum._curve)[0]) == 0
        assert spectrum.peak.text() == "--"

    def test_clearing_drops_the_hover_index(self, spectrum, qtbot):
        """Finding 3, final whole-branch review.

        ``clear()`` dropped the curve and the trail but never the overlay's
        search index, so hovering a blank plot kept reporting a sample from
        before the clear.
        """
        with qtbot.waitSignal(spectrum.framePainted, timeout=2000):
            spectrum.show_traces(tone())
        spectrum.clear()
        assert spectrum.overlay.hover_text(0.0, 0.0) == ""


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

    def test_a_changed_frequency_axis_restarts_the_buffer_on_a_linear_scale(
        self, waterfall, qtbot
    ):
        """Rows describing different frequencies must not be stacked.

        On a linear scale the columns are the FFT's own bins, so a capture of a
        different *duration* has a different axis and the old rows would be
        misaligned against the new one. Duration, not sample count: bin spacing
        is 1/duration, and changing only the sample count moves Nyquist while
        leaving the spacing — and so the columns — alone.
        """
        waterfall.logarithmic.setChecked(False)
        with qtbot.waitSignal(waterfall.framePainted, timeout=2000):
            waterfall.show_traces(tone(n=2000, span_s=1e-2))
        with qtbot.waitSignal(waterfall.framePainted, timeout=2000):
            waterfall.show_traces(tone(n=2000, span_s=4e-2))
        assert waterfall.rows == 1

    def test_the_log_scale_survives_a_change_of_timebase(self, waterfall, qtbot):
        """A welcome consequence of resampling: the history is not thrown away.

        The log grid is defined by the selected range, not by the transform's
        length, so rows taken at different sample counts land on the same
        columns and remain comparable.
        """
        assert waterfall.logarithmic.isChecked()
        with qtbot.waitSignal(waterfall.framePainted, timeout=2000):
            waterfall.show_traces(tone(n=4000, span_s=4e-2))
        with qtbot.waitSignal(waterfall.framePainted, timeout=2000):
            waterfall.show_traces(tone(n=2000, span_s=1e-2))
        assert waterfall.rows == 2, "a different timebase should not wipe a log waterfall"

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

    def test_the_range_control_bounds_the_frequency_axis(self, waterfall, qtbot):
        """A few-kHz tone in a 300 kHz Nyquist is one pixel wide at full span."""
        waterfall.frequency_range.low.setValue(200.0)
        waterfall.frequency_range.high.setValue(5000.0)
        with qtbot.waitSignal(waterfall.framePainted, timeout=2000):
            waterfall.show_traces(tone())
        assert waterfall._extent == pytest.approx((math.log10(200.0), math.log10(5000.0)))

    def test_a_range_wider_than_nyquist_is_clamped(self, waterfall, qtbot):
        waterfall.frequency_range.high.setValue(500_000.0)
        with qtbot.waitSignal(waterfall.framePainted, timeout=2000):
            # 2000 samples over 10 ms is 200 kSa/s, so Nyquist is 100 kHz --
            # ask for more than the data has and it should stop at the data.
            waterfall.show_traces(tone(n=2000, span_s=1e-2))
        assert 10 ** waterfall._extent[1] <= 100e3 + 1

    def test_the_frequency_axis_is_logarithmic_by_default(self, waterfall, qtbot):
        """The columns are resampled onto a log grid, so the extent is log10.

        Drawing linearly spaced FFT bins against a log axis would place every
        column wrongly -- the same error as a spectrogram rendered with imshow
        on a log axis, which looks entirely plausible and is not.
        """
        assert waterfall.logarithmic.isChecked()
        waterfall.frequency_range.low.setValue(100.0)
        waterfall.frequency_range.high.setValue(10_000.0)
        with qtbot.waitSignal(waterfall.framePainted, timeout=2000):
            waterfall.show_traces(tone())
        assert waterfall._extent == pytest.approx((2.0, 4.0))
        assert waterfall.image.image.shape[0] == LOG_COLUMNS

    def test_a_tone_lands_where_the_log_axis_says(self, waterfall, qtbot):
        """The resampling must put a known tone in the right column."""
        waterfall.frequency_range.low.setValue(100.0)
        waterfall.frequency_range.high.setValue(100_000.0)
        with qtbot.waitSignal(waterfall.framePainted, timeout=2000):
            waterfall.show_traces(tone(frequency_hz=1000.0, n=4000, span_s=2e-2))
        column = int(np.argmax(waterfall.image.image[:, 0]))
        low, high = waterfall._extent
        placed = 10 ** (low + (high - low) * (column + 0.5) / LOG_COLUMNS)
        assert placed == pytest.approx(1000.0, rel=0.05)

    def test_switching_to_linear_changes_the_coordinates(self, waterfall, qtbot):
        waterfall.frequency_range.low.setValue(100.0)
        waterfall.frequency_range.high.setValue(10_000.0)
        waterfall.logarithmic.setChecked(False)
        with qtbot.waitSignal(waterfall.framePainted, timeout=2000):
            waterfall.show_traces(tone())
        assert waterfall._extent == pytest.approx((100.0, 10_000.0))

    def test_switching_the_scale_discards_the_history(self, waterfall, qtbot):
        """Log and linear rows are different grids; stacking them is meaningless."""
        with qtbot.waitSignal(waterfall.framePainted, timeout=2000):
            waterfall.show_traces(tone())
        waterfall.logarithmic.setChecked(False)
        assert waterfall.rows == 0

    def test_changing_the_range_discards_the_history(self, waterfall, qtbot):
        with qtbot.waitSignal(waterfall.framePainted, timeout=2000):
            waterfall.show_traces(tone())
        waterfall.frequency_range.high.setValue(8000.0)
        assert waterfall.rows == 0

    def test_the_detail_control_multiplies_the_plotted_bins(self, waterfall, qtbot):
        """Zero-padding: more points, same resolution, a legible image.

        Checked on the linear scale, where the image width follows the bin
        count directly. On the log scale the width is fixed at LOG_COLUMNS and
        padding instead feeds the resampling more source bins.
        """
        waterfall.logarithmic.setChecked(False)
        waterfall.detail.setCurrentText("1x")
        with qtbot.waitSignal(waterfall.framePainted, timeout=2000):
            waterfall.show_traces(tone())
        plain = waterfall.image.image.shape[0]
        waterfall.detail.setCurrentText("4x")
        with qtbot.waitSignal(waterfall.framePainted, timeout=2000):
            waterfall.show_traces(tone())
        padded = waterfall.image.image.shape[0]
        assert padded == pytest.approx(4 * plain, rel=0.02)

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

    def test_axes_say_uncalibrated_until_a_trace_says_otherwise(self, xy):
        """An unlabelled axis must not imply a traceable scale."""
        assert "uncalibrated" in xy.plot.getAxis("left").labelText
        assert "uncalibrated" in xy.plot.getAxis("bottom").labelText

    def test_axes_drop_the_qualifier_when_the_scale_is_traceable(self, xy, qtbot):
        traces = make_traces(channels=("A", "B"), volts_absolute=True)
        with qtbot.waitSignal(xy.framePainted, timeout=2000):
            xy.show_traces(traces)
        assert "uncalibrated" not in xy.plot.getAxis("left").labelText
        assert "uncalibrated" not in xy.plot.getAxis("bottom").labelText

    def test_each_axis_follows_its_own_channel(self, xy, qtbot):
        """One channel may be traceable while the other is not (D-0022).

        The X/Y axes map one-to-one onto channels --- B across, A up --- so
        each carries its own channel's provenance. The time-domain view has one
        Y axis for both channels and must take the conservative answer over
        them; here that would be wrong in the other direction, hiding a good
        scale behind a bad one.
        """
        traces = make_traces(channels=("A", "B"), volts_absolute=True)
        traces.traces["B"] = replace(traces["B"], volts_are_absolute=False)
        with qtbot.waitSignal(xy.framePainted, timeout=2000):
            xy.show_traces(traces)
        assert "uncalibrated" not in xy.plot.getAxis("left").labelText, "A is absolute"
        assert "uncalibrated" in xy.plot.getAxis("bottom").labelText, "B is not"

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

    def test_dropping_to_one_channel_clears_the_hover_index(self, xy, qtbot):
        """Finding 3, final whole-branch review.

        Unlike ``SpectrumView.draw``'s "channel not captured" branch, this
        early return left the overlay's search index holding the last
        two-channel figure, so hovering a plot that says "needs both"
        reported a stale sample rather than nothing.
        """
        xy.plot.setXRange(0.0, 3.5, padding=0)
        xy.plot.setYRange(0.0, 3.5, padding=0)
        with qtbot.waitSignal(xy.framePainted, timeout=2000):
            xy.show_traces(tone(channels=("A", "B")))
        with qtbot.waitSignal(xy.framePainted, timeout=2000):
            xy.show_traces(tone(channels=("A",)))
        assert xy.status.text() == NEEDS_BOTH
        assert xy.overlay.hover_text(1.0, 1.0) == ""

    def test_clearing_drops_the_hover_index(self, xy, qtbot):
        xy.plot.setXRange(0.0, 3.5, padding=0)
        xy.plot.setYRange(0.0, 3.5, padding=0)
        with qtbot.waitSignal(xy.framePainted, timeout=2000):
            xy.show_traces(tone(channels=("A", "B")))
        xy.clear()
        assert xy.overlay.hover_text(1.0, 1.0) == ""

    def test_persistence_demotes_each_figure(self, xy, qtbot):
        xy.persistence.persist.setChecked(True)
        for _ in range(4):
            with qtbot.waitSignal(xy.framePainted, timeout=2000):
                xy.show_traces(tone(channels=("A", "B")))
        assert xy.trail.frames == 3, "each new figure demotes the last"

    def test_the_trail_is_bounded_by_the_depth(self, xy, qtbot):
        xy.persistence.persist.setChecked(True)
        xy.persistence.depth.setValue(5)
        for _ in range(15):
            with qtbot.waitSignal(xy.framePainted, timeout=2000):
                xy.show_traces(tone(channels=("A", "B")))
        assert xy.trail.frames == 5

    def test_turning_persistence_off_drops_the_trail(self, xy, qtbot):
        xy.persistence.persist.setChecked(True)
        for _ in range(3):
            with qtbot.waitSignal(xy.framePainted, timeout=2000):
                xy.show_traces(tone(channels=("A", "B")))
        xy.persistence.persist.setChecked(False)
        assert xy.trail.frames == 0

    def test_nothing_is_kept_while_persistence_is_off(self, xy, qtbot):
        for _ in range(4):
            with qtbot.waitSignal(xy.framePainted, timeout=2000):
                xy.show_traces(tone(channels=("A", "B")))
        assert xy.trail.frames == 0

    def test_the_cursor_readout_is_in_volts_on_both_axes(self, xy, qtbot):
        # The view is never shown in this fixture, so pyqtgraph's own
        # auto-range never runs (no paint or resize event ever fires); pin
        # the range explicitly, as tests/test_gui_cursors.py's own fixture
        # does for the same reason, rather than relying on it.
        xy.plot.setXRange(0.0, 3.5, padding=0)
        xy.plot.setYRange(0.0, 3.5, padding=0)
        with qtbot.waitSignal(xy.framePainted, timeout=2000):
            xy.show_traces(tone(channels=("A", "B")))
        xy.cursors.x_cursors.setChecked(True)
        xy.cursors.y_cursors.setChecked(True)
        text = xy.cursors.readout.text()
        assert text.startswith("X") and " V" in text
        assert "Y" in text and text.count(" V") >= 2

    def test_the_xy_readout_has_no_reciprocal(self, xy, qtbot):
        """1/delta on a voltage axis is not a frequency and is meaningless."""
        xy.plot.setXRange(0.0, 3.5, padding=0)
        xy.plot.setYRange(0.0, 3.5, padding=0)
        with qtbot.waitSignal(xy.framePainted, timeout=2000):
            xy.show_traces(tone(channels=("A", "B")))
        xy.cursors.x_cursors.setChecked(True)
        text = xy.cursors.readout.text()
        assert "Δ" in text and "1/Δ" not in text

    def test_hovering_names_the_nearest_sample(self, xy, qtbot):
        """The hover readout is the only route ``hover_text`` has to the screen."""
        xy.plot.setXRange(0.0, 3.5, padding=0)
        xy.plot.setYRange(0.0, 3.5, padding=0)
        with qtbot.waitSignal(xy.framePainted, timeout=2000):
            xy.show_traces(tone(channels=("A", "B")))
        xs, ys = plotted(xy._curve)
        view = xy.plot.getPlotItem().getViewBox()
        scene_pos = view.mapViewToScene(QPointF(float(xs[0]), float(ys[0])))
        xy._on_hover(scene_pos)
        assert "A against B" in xy.cursors.readout.text()

    def test_the_aspect_ratio_is_locked_by_default(self, xy):
        """An unlocked aspect turns every ellipse into the window's shape."""
        assert xy.square.isChecked()
        assert xy.plot.getPlotItem().getViewBox().state["aspectLocked"] == 1.0

    def test_the_aspect_lock_can_be_released(self, xy):
        xy.square.setChecked(False)
        assert xy.plot.getPlotItem().getViewBox().state["aspectLocked"] is False


class TestFrequencyRangeControl:
    """The shared low/high control, used by both frequency displays."""

    @pytest.fixture
    def control(self, qtbot):
        """Return a FrequencyRange owned by qtbot."""
        from bitscope.gui.views.controls import FrequencyRange

        widget = FrequencyRange()
        qtbot.addWidget(widget)
        return widget

    def test_it_reports_what_was_set(self, control):
        control.low.setValue(50.0)
        control.high.setValue(5000.0)
        assert control.range_hz == (50.0, 5000.0)

    def test_an_inverted_range_is_pushed_apart(self, control):
        """A degenerate range is not a view, and on a log axis it divides by zero."""
        control.low.setValue(5000.0)
        control.high.setValue(100.0)
        low, high = control.range_hz
        assert high > low, f"range collapsed to {low}..{high}"

    def test_zero_cannot_be_selected(self, control):
        """Zero hertz has nowhere to go on a logarithmic axis."""
        control.low.setValue(0.0)
        assert control.low.value() > 0

    def test_limiting_clamps_to_what_the_capture_covers(self, control):
        control.limit(8000.0)
        control.high.setValue(500_000.0)
        assert control.high.value() == pytest.approx(8000.0)

    def test_limiting_is_silent(self, control, qtbot):
        """Bookkeeping, not a user action -- the caller is already redrawing."""
        with qtbot.assertNotEmitted(control.changed):
            control.limit(8000.0)

    def test_changing_either_end_announces_it(self, control, qtbot):
        with qtbot.waitSignal(control.changed, timeout=1000):
            control.low.setValue(200.0)
        with qtbot.waitSignal(control.changed, timeout=1000):
            control.high.setValue(9000.0)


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


def test_the_waterfall_transforms_only_the_evenly_sampled_part(waterfall, qtbot, monkeypatch):
    """Same rule as the spectrum: half the record is sampled at another rate."""
    import bitscope.gui.views.waterfall as wf

    seen = []
    real = wf.spectrum

    def spy(samples, rate, **kwargs):
        seen.append(len(samples))
        return real(samples, rate, **kwargs)

    monkeypatch.setattr(wf, "spectrum", spy)
    with qtbot.waitSignal(waterfall.framePainted, timeout=2000):
        waterfall.show_traces(split_tone(n=4000))
    assert seen, "the waterfall never transformed anything"
    assert seen[-1] == 2000, "the waterfall transformed the whole record"
