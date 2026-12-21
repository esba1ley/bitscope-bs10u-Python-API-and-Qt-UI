"""Signal analysis: spectra, frequency estimation, and display accumulators.

Everything here is pure numpy, so it runs with no instrument and no Qt. Tested
against analytically known signals rather than against recorded data, because
the point is that the maths is right, not that it reproduces one capture.
"""

from __future__ import annotations

import numpy as np
import pytest

from bitscope.analysis import (
    WINDOWS,
    PersistenceAccumulator,
    WaterfallBuffer,
    detrend,
    estimate_frequency,
    estimate_frequency_crossings,
    fit_sinusoid,
    harmonics,
    log_resample,
    psd,
    spectrum,
    window_of,
)

RATE = 100_000.0
TONE = 1000.0


def sine(frequency=TONE, amplitude=1.65, offset=1.65, n=4000, rate=RATE, phase=0.0):
    """Build a clean sinusoid with known parameters."""
    t = np.arange(n) / rate
    return t, offset + amplitude * np.sin(2 * np.pi * frequency * t + phase)


def square(frequency=TONE, amplitude=2.5, offset=2.5, n=4000, rate=RATE, phase=0.0):
    """Build a clean square wave with known parameters.

    Deliberately ideal-edged, which is what the instrument actually sees: a
    100 MHz front end sampled at a few hundred kSa/s puts the whole transition
    between two samples.
    """
    t = np.arange(n) / rate
    wave = np.where(np.sin(2 * np.pi * frequency * t + phase) >= 0.0, 1.0, -1.0)
    return t, offset + amplitude * wave


# -- windows --------------------------------------------------------------


class TestLogResample:
    """Putting linear FFT bins onto a logarithmic grid."""

    @staticmethod
    def _spectrum(frequency=1000.0, extra=None):
        t = np.arange(6000) / 300_000.0
        values = np.sin(2 * np.pi * frequency * t)
        if extra:
            values = values + 0.1 * np.sin(2 * np.pi * extra * t)
        return spectrum(values, 300_000.0)

    def test_the_grid_is_logarithmically_spaced(self):
        frequencies, levels = self._spectrum()
        grid, _row = log_resample(frequencies, levels, 20.0, 20_000.0, columns=100)
        ratios = grid[1:] / grid[:-1]
        assert np.allclose(ratios, ratios[0]), "a log grid has a constant ratio"

    def test_the_output_is_the_width_asked_for(self):
        frequencies, levels = self._spectrum()
        grid, row = log_resample(frequencies, levels, 20.0, 20_000.0, columns=321)
        assert len(grid) == len(row) == 321

    def test_a_tone_lands_in_the_right_cell(self):
        frequencies, levels = self._spectrum(frequency=1000.0)
        grid, row = log_resample(frequencies, levels, 20.0, 100_000.0, columns=400)
        assert grid[row.argmax()] == pytest.approx(1000.0, rel=0.02)

    def test_peak_hold_keeps_a_narrow_line_where_the_grid_is_coarse(self):
        """Averaging would bury it, which is the one thing a spectrum must not do.

        High in the band many bins fall in one cell. A -20 dB tone there has to
        survive at -20 dB, not be diluted by its quiet neighbours.
        """
        frequencies, levels = self._spectrum(frequency=1000.0, extra=50_000.0)
        grid, row = log_resample(frequencies, levels, 20.0, 140_000.0, columns=400)
        near = (grid > 45_000) & (grid < 55_000)
        assert row[near].max() == pytest.approx(-20.0, abs=1.0)

    def test_cells_between_bins_are_interpolated_not_left_empty(self):
        """Low in the band the grid is finer than the bins."""
        frequencies, levels = self._spectrum()
        _grid, row = log_resample(frequencies, levels, 20.0, 20_000.0, columns=2000)
        assert np.isfinite(row).all(), "an unfilled cell would render as a hole"

    def test_an_inverted_or_zero_range_is_refused(self):
        frequencies, levels = self._spectrum()
        with pytest.raises(ValueError, match="need 0 < low_hz < high_hz"):
            log_resample(frequencies, levels, 0.0, 1000.0)
        with pytest.raises(ValueError, match="need 0 < low_hz < high_hz"):
            log_resample(frequencies, levels, 5000.0, 1000.0)

    def test_mismatched_inputs_are_refused(self):
        with pytest.raises(ValueError, match="frequencies and"):
            log_resample([1.0, 2.0, 3.0], [1.0, 2.0], 1.0, 10.0)

    def test_a_zero_width_output_is_refused(self):
        frequencies, levels = self._spectrum()
        with pytest.raises(ValueError, match="columns must be at least 1"):
            log_resample(frequencies, levels, 20.0, 20_000.0, columns=0)


class TestZeroPadding:
    """Padding interpolates between bins; it does not create resolution."""

    def test_padding_multiplies_the_number_of_points(self):
        _t, values = sine()
        plain, _ = spectrum(values, RATE)
        padded, _ = spectrum(values, RATE, pad=4)
        assert len(padded) == pytest.approx(4 * len(plain), rel=0.01)

    def test_padding_preserves_the_amplitude(self):
        """An interpolated display must not change what it displays."""
        _t, values = sine(amplitude=1.0, offset=0.0)
        _f, plain = spectrum(values, RATE, reference=1.0)
        _f, padded = spectrum(values, RATE, reference=1.0, pad=4)
        assert padded.max() == pytest.approx(plain.max(), abs=0.1)

    def test_padding_preserves_the_peak_frequency(self):
        _t, values = sine(frequency=3000.0)
        frequencies, levels = spectrum(values, RATE, pad=8)
        assert frequencies[levels.argmax()] == pytest.approx(3000.0, rel=0.01)

    def test_padding_does_not_separate_two_close_tones(self):
        """The honest limit: resolution is 1/duration whatever the padding.

        Two tones closer together than one bin stay one peak no matter how
        finely the space between bins is interpolated.
        """
        t = np.arange(4000) / RATE
        spacing = RATE / 4000  # exactly one bin apart is resolvable; a third is not
        close = np.sin(2 * np.pi * 5000.0 * t) + np.sin(2 * np.pi * (5000.0 + spacing / 3) * t)
        frequencies, levels = spectrum(close, RATE, pad=8)
        near = (frequencies > 4000) & (frequencies < 6000)
        peaks = sum(
            1
            for i in range(1, near.sum() - 1)
            if levels[near][i] > levels[near][i - 1]
            and levels[near][i] > levels[near][i + 1]
            and levels[near][i] > -20
        )
        assert peaks == 1, f"padding appeared to resolve {peaks} peaks; it cannot"

    def test_a_pad_below_one_is_refused(self):
        _t, values = sine()
        with pytest.raises(ValueError, match="pad must be at least 1"):
            spectrum(values, RATE, pad=0)


class TestDetrend:
    """Baseline removal, and why the default is what it is."""

    def test_constant_removes_the_mean(self):
        values = np.array([1.0, 2.0, 3.0, 4.0]) + 100.0
        assert detrend(values, "constant").mean() == pytest.approx(0.0)

    def test_linear_removes_a_ramp(self):
        ramp = np.linspace(0.0, 10.0, 100)
        assert np.allclose(detrend(ramp, "linear"), 0.0, atol=1e-9)

    def test_constant_does_not_remove_a_ramp(self):
        ramp = np.linspace(0.0, 10.0, 100)
        assert np.ptp(detrend(ramp, "constant")) == pytest.approx(10.0)

    def test_none_leaves_the_record_alone(self):
        values = np.array([1.0, 2.0, 3.0]) + 50.0
        assert np.allclose(detrend(values, "none"), values)

    def test_an_unknown_method_is_refused_by_name(self):
        with pytest.raises(ValueError, match="unknown detrend"):
            detrend([1.0, 2.0], "quadratic")

    def test_the_default_is_mean_removal(self):
        values = np.array([1.0, 2.0, 3.0]) + 7.0
        assert np.allclose(detrend(values), detrend(values, "constant"))

    def test_removing_the_bias_is_what_keeps_dc_out_of_the_way(self):
        """Without it a 1.65 V offset puts DC at 0 dB and its neighbour at -6."""
        _t, values = sine(offset=1.65, amplitude=1.65)
        _f, kept = spectrum(values, RATE, baseline="none")
        _f, removed = spectrum(values, RATE, baseline="constant")
        assert kept[0] == pytest.approx(0.0, abs=0.1), "DC should dominate untreated"
        assert removed[0] < -40, f"DC still at {removed[0]:.1f} dB after detrending"

    def test_linear_detrending_is_wrong_for_an_oscillating_signal(self):
        """Measured, and the reason "constant" is the default rather than MATLAB's.

        A straight line fitted to a sinusoid generally has a non-zero slope ---
        it is fitting the waveform, not a trend --- so subtracting it injects a
        ramp that was never there, and a ramp is broadband low-frequency
        energy. The damage is worst exactly where the result was best: on a
        coherently sampled tone, whose floor is otherwise excellent.
        """
        _t, values = sine(offset=1.65, amplitude=1.65)  # exactly 40 cycles
        _f, constant = spectrum(values, RATE, baseline="constant")
        _f, linear = spectrum(values, RATE, baseline="linear")
        assert linear[1:6].mean() > constant[1:6].mean() + 40, (
            f"constant {constant[1:6].mean():.0f} dB, linear {linear[1:6].mean():.0f} dB; "
            "linear should visibly wreck the low-frequency floor here"
        )

    def test_a_line_fitted_to_a_sinusoid_has_a_slope_at_all(self):
        """The premise of the warning above, stated as its own fact."""
        _t, values = sine(offset=1.65, amplitude=1.65)
        index = np.arange(len(values), dtype=float)
        slope, _intercept = np.polyfit(index, values, 1)
        assert abs(slope * len(values)) > 0.01, "expected a spurious fitted trend"

    def test_linear_detrending_wins_when_the_drift_is_real(self):
        """Which is why it is offered at all."""
        _t, values = sine(offset=1.65, amplitude=1.65)
        drifting = values + np.linspace(0.0, 0.3, len(values))
        _f, constant = spectrum(drifting, RATE, baseline="constant")
        _f, linear = spectrum(drifting, RATE, baseline="linear")
        assert linear[1:6].mean() < constant[1:6].mean()


@pytest.mark.parametrize("function", ["spectrum", "psd", "estimate_frequency"])
def test_every_frequency_function_removes_the_bias_by_default(function):
    """A bias must not reach any transform; the default says so for all of them."""
    import inspect

    from bitscope import analysis

    assert (
        inspect.signature(getattr(analysis, function)).parameters["baseline"].default
        == "constant"
    )


def test_psd_detrends_each_segment_not_the_record():
    """Welch's robustness to a wandering baseline depends on it being per segment."""
    t, values = sine(n=8192)
    wandering = values + 0.5 * np.sin(2 * np.pi * 3.0 * t)  # slow, sub-segment
    _f, flat = psd(values, RATE, segment=1024)
    _f, drifting = psd(wandering, RATE, segment=1024)
    assert drifting[1:6].mean() == pytest.approx(flat[1:6].mean(), abs=15)


@pytest.mark.parametrize("name", WINDOWS)
def test_every_named_window_builds(name):
    assert len(window_of(name, 64)) == 64


def test_a_rectangular_window_is_all_ones():
    assert np.all(window_of("rectangular", 16) == 1.0)


def test_an_unknown_window_is_refused_by_name():
    with pytest.raises(ValueError, match="unknown window"):
        window_of("gaussian", 16)


# -- spectrum -------------------------------------------------------------


def test_a_tone_appears_at_its_own_frequency():
    _, values = sine()
    freqs, db = spectrum(values, RATE)
    assert freqs[np.argmax(db)] == pytest.approx(TONE, abs=RATE / len(values))


def test_the_peak_is_the_reference_by_default():
    _, values = sine()
    _, db = spectrum(values, RATE)
    assert db.max() == pytest.approx(0.0)


@pytest.mark.parametrize("window", WINDOWS)
def test_amplitude_is_recovered_whatever_the_window(window):
    """Coherent gain is divided out, so windows do not change the reading."""
    _, values = sine(amplitude=1.0, offset=0.0)
    _, db = spectrum(values, RATE, window=window, reference=1.0)
    assert db.max() == pytest.approx(0.0, abs=0.5)


def test_a_dc_offset_does_not_dominate():
    """The mean is removed, so a large offset must not swamp a small tone."""
    _, values = sine(amplitude=0.01, offset=100.0)
    freqs, db = spectrum(values, RATE)
    assert freqs[np.argmax(db)] == pytest.approx(TONE, abs=50)


def test_two_tones_both_appear():
    t = np.arange(4000) / RATE
    values = np.sin(2 * np.pi * 1000 * t) + np.sin(2 * np.pi * 2500 * t)
    freqs, db = spectrum(values, RATE)
    for tone in (1000.0, 2500.0):
        band = np.abs(freqs - tone) < 40
        assert db[band].max() > -6, f"{tone} Hz missing"


def test_silence_does_not_produce_infinities():
    _, db = spectrum(np.zeros(256), RATE)
    assert np.all(np.isfinite(db))


def test_a_record_too_short_is_refused():
    with pytest.raises(ValueError, match="at least two samples"):
        spectrum([1.0], RATE)


# -- power spectral density -----------------------------------------------


def test_psd_finds_the_tone():
    _, values = sine()
    freqs, db = psd(values, RATE, segment=1024)
    assert freqs[np.argmax(db)] == pytest.approx(TONE, abs=RATE / 1024)


def test_psd_resolution_follows_the_segment_length():
    _, values = sine()
    short, _ = psd(values, RATE, segment=256)
    long, _ = psd(values, RATE, segment=2048)
    assert len(long) > len(short)


def test_psd_averaging_reduces_the_spread_of_a_noise_floor():
    """The reason to prefer Welch over a single periodogram."""
    rng = np.random.default_rng(0)
    noise = rng.normal(0, 1, 8192)
    _, single = psd(noise, RATE, segment=8192, overlap=0.0)
    _, averaged = psd(noise, RATE, segment=512, overlap=0.5)
    assert averaged.std() < single.std()


def test_a_segment_longer_than_the_record_is_clamped():
    _, values = sine(n=300)
    freqs, _ = psd(values, RATE, segment=4096)
    assert len(freqs) == 300 // 2 + 1


def test_an_impossible_overlap_is_refused():
    _, values = sine()
    for bad in (-0.1, 1.0, 1.5):
        with pytest.raises(ValueError, match="overlap"):
            psd(values, RATE, overlap=bad)


# -- frequency estimation -------------------------------------------------


@pytest.mark.parametrize("frequency", [250.0, 1000.0, 3333.0, 12345.0])
def test_frequency_is_estimated_within_a_fraction_of_a_bin(frequency):
    """Interpolation should beat the bin spacing, which is 25 Hz here."""
    _, values = sine(frequency=frequency)
    assert estimate_frequency(values, RATE) == pytest.approx(frequency, rel=0.002)


def test_an_off_bin_tone_is_still_found_accurately():
    """The case a bare argmax gets wrong."""
    _, values = sine(frequency=1012.5)
    bin_spacing = RATE / 4000
    assert estimate_frequency(values, RATE) == pytest.approx(1012.5, abs=bin_spacing / 2)


def test_silence_yields_no_frequency_rather_than_nonsense():
    assert estimate_frequency(np.zeros(1000), RATE) == 0.0


def test_a_record_too_short_yields_no_frequency():
    assert estimate_frequency([1.0, 2.0], RATE) == 0.0


# -- frequency estimation from zero crossings -----------------------------

BIN_SPACING = RATE / 4000  # 25 Hz


def test_the_fft_estimator_is_biased_by_where_a_tone_sits_within_a_bin():
    """Why a second estimator has to exist.

    Parabolic interpolation of an FFT peak is not merely imprecise, it is
    *biased*, and the bias depends on the fractional bin position. Repeating
    the capture cannot average it away, so it lands whole in any constant
    derived from it.
    """
    centred = 40 * BIN_SPACING
    off_centre = 40.3 * BIN_SPACING
    _, on_bin = sine(frequency=centred)
    _, off_bin = sine(frequency=off_centre)
    assert abs(estimate_frequency(on_bin, RATE) / centred - 1) < 10e-6
    assert abs(estimate_frequency(off_bin, RATE) / off_centre - 1) > 100e-6


@pytest.mark.parametrize("fraction", [0.0, 0.1, 0.3, 0.5, 0.7, 0.9])
def test_crossings_estimate_a_sine_anywhere_within_a_bin(fraction):
    """The property the FFT estimator lacks: no dependence on bin position."""
    frequency = (40 + fraction) * BIN_SPACING
    _, values = sine(frequency=frequency)
    assert estimate_frequency_crossings(values, RATE) == pytest.approx(frequency, rel=50e-6)


@pytest.mark.parametrize("fraction", [0.0, 0.3, 0.7])
def test_crossings_estimate_an_ideal_square_wave(fraction):
    """Looser than the sine, because an ideal edge carries no slope to interpolate.

    The crossing instant is only known to within the sample interval, so
    accuracy comes from fitting many crossings rather than from any one.
    """
    frequency = (40 + fraction) * BIN_SPACING
    _, values = square(frequency=frequency)
    assert estimate_frequency_crossings(values, RATE) == pytest.approx(frequency, rel=200e-6)


def test_crossings_ignore_a_dc_offset():
    _, values = square(frequency=1007.5, offset=10.0)
    assert estimate_frequency_crossings(values, RATE) == pytest.approx(1007.5, rel=200e-6)


def test_a_record_without_crossings_yields_no_frequency():
    assert estimate_frequency_crossings(np.full(1000, 2.5), RATE) == 0.0


def test_a_record_with_only_one_crossing_yields_no_frequency():
    _, values = square(frequency=10.0)  # a 100 ms period inside a 40 ms record
    assert estimate_frequency_crossings(values, RATE) == 0.0


def test_a_record_too_short_yields_no_crossing_frequency():
    assert estimate_frequency_crossings([1.0, 2.0], RATE) == 0.0


# -- sinusoid fitting -----------------------------------------------------


def test_a_fit_recovers_amplitude_and_offset():
    _, values = sine(amplitude=1.65, offset=1.65)
    _, amplitude, _, offset = fit_sinusoid(values, RATE, TONE)
    assert amplitude == pytest.approx(1.65, rel=1e-6)
    assert offset == pytest.approx(1.65, rel=1e-6)


@pytest.mark.parametrize("phase", [0.0, np.pi / 4, np.pi / 2, np.pi, 3 * np.pi / 2])
def test_a_fit_recovers_phase(phase):
    _, values = sine(phase=phase, offset=0.0)
    _, _, fitted_phase, _ = fit_sinusoid(values, RATE, TONE)
    assert np.cos(fitted_phase - phase) == pytest.approx(1.0, abs=1e-6)


def test_the_fitted_curve_tracks_the_samples():
    _, values = sine()
    fitted, *_ = fit_sinusoid(values, RATE, TONE)
    assert np.sqrt(np.mean((fitted - values) ** 2)) < 1e-6


# -- harmonic signatures --------------------------------------------------


def test_a_sawtooth_has_every_harmonic_falling_as_one_over_n():
    t = np.arange(8000) / RATE
    saw = 2 * ((t * TONE) % 1.0) - 1
    levels = harmonics(saw, RATE, TONE, count=5)
    for order in range(2, 6):
        assert levels[order] == pytest.approx(20 * np.log10(1 / order), abs=0.5)


def test_a_square_has_odd_harmonics_and_suppressed_even_ones():
    t = np.arange(8000) / RATE
    square = np.sign(np.sin(2 * np.pi * TONE * t))
    levels = harmonics(square, RATE, TONE, count=5)
    assert levels[3] == pytest.approx(20 * np.log10(1 / 3), abs=0.5)
    assert levels[5] == pytest.approx(20 * np.log10(1 / 5), abs=0.5)
    assert levels[2] < -30
    assert levels[4] < -30


def test_a_pure_sine_has_no_harmonics():
    _, values = sine()
    assert max(harmonics(values, RATE, TONE).values()) < -60


def test_a_nonsense_fundamental_is_refused():
    _, values = sine()
    with pytest.raises(ValueError, match="must be positive"):
        harmonics(values, RATE, 0.0)


# -- persistence ----------------------------------------------------------


def make_accumulator(**kwargs):
    defaults = {
        "time_bins": 100,
        "volt_bins": 80,
        "time_range": (0.0, 1.0),
        "volt_range": (-1.0, 1.0),
    }
    return PersistenceAccumulator(**{**defaults, **kwargs})


def test_a_new_accumulator_is_empty():
    acc = make_accumulator()
    assert acc.traces == 0
    assert not acc.image.any()


def test_adding_a_trace_marks_the_grid():
    acc = make_accumulator()
    t = np.linspace(0, 1, 200)
    acc.add(t, np.sin(2 * np.pi * t))
    assert acc.traces == 1
    assert acc.image.any()


def test_repeating_a_trace_deepens_the_same_path():
    """Density is the point: the same signal twice must be twice as bright."""
    acc = make_accumulator()
    t = np.linspace(0, 1, 200)
    values = np.sin(2 * np.pi * t)
    acc.add(t, values)
    first = acc.image.copy()
    acc.add(t, values)
    assert np.allclose(acc.image, 2 * first)


def test_consecutive_samples_are_joined_rather_than_plotted_as_points():
    """A fast edge must not appear as a gap.

    Two samples spanning most of the voltage range should fill the bins
    between them, not mark only the two endpoints.
    """
    acc = make_accumulator(time_bins=4, volt_bins=100)
    acc.add([0.0, 0.3], [-0.9, 0.9])
    filled = np.count_nonzero(acc.image[0])
    assert filled > 50, f"only {filled} bins filled; the edge is not connected"


def test_a_span_is_joined_across_time_as_well_as_voltage():
    """Zooming in must not break the trace into stripes.

    When the grid is finer than the sample rate, each pair of samples covers
    several columns. Drawing the pair as a vertical bar in the earlier sample's
    column leaves the columns between it empty.
    """
    acc = make_accumulator(time_bins=200, volt_bins=100)
    t = np.linspace(0, 1, 21)
    acc.add(t, np.linspace(-0.9, 0.9, 21))
    occupied = np.count_nonzero(acc.image.sum(axis=1))
    assert occupied > 180, f"only {occupied} of 200 columns drawn; the trace is broken up"


def test_subdividing_a_span_does_not_change_the_coarse_case():
    """A grid coarser than the sample rate must behave exactly as before."""
    acc = make_accumulator(time_bins=4, volt_bins=100)
    acc.add([0.0, 0.3], [-0.9, 0.9])
    assert not acc.image[1:].any(), "the span belongs to one column at this resolution"
    assert np.count_nonzero(acc.image[0]) > 50


def test_samples_outside_the_voltage_range_clip_rather_than_vanish():
    """A clipped signal should pile up at the boundary, not disappear."""
    acc = make_accumulator()
    t = np.linspace(0, 1, 100)
    acc.add(t, np.full_like(t, 5.0))
    assert acc.image[:, -1].any()


def test_samples_outside_the_time_range_are_dropped_not_piled_at_the_edge():
    """Time is not clipped the way voltage is.

    A sample taken at a moment the view does not cover is evidence about that
    moment, not about the edge of the window. Crediting it to the edge column
    invents data that was never measured there.
    """
    acc = make_accumulator(time_range=(0.4, 0.6))
    t = np.linspace(0.0, 1.0, 1001)
    acc.add(t, np.zeros_like(t))
    occupied = np.flatnonzero(acc.image.sum(axis=1))
    assert occupied.size, "the in-range samples should still be drawn"
    # Nothing may accumulate beyond what the 0.4..0.6 window actually contains.
    weights = acc.image.sum(axis=1)
    typical = np.median(weights[weights > 0])
    assert weights[0] <= 2 * typical, "samples before the window piled into column 0"
    assert weights[-1] <= 2 * typical, "samples after the window piled into the last column"


def test_a_long_trace_seen_through_a_short_window_stays_visible():
    """The regression this guards: out-of-range time swamping normalised().

    A 2 ms capture viewed through an 80 us window put 96 % of its samples into
    two columns. Since :meth:`normalised` divides by the grid maximum, the real
    data rendered at under 1 % brightness --- a black image.
    """
    acc = make_accumulator(time_bins=480, volt_bins=360, time_range=(0.4, 0.6))
    t = np.linspace(0.0, 1.0, 4000)
    acc.add(t, np.sin(2 * np.pi * t))
    assert acc.normalised().max() == pytest.approx(1.0)
    # Every occupied column should carry comparable weight, rather than two
    # edge columns dwarfing the rest.
    weights = acc.image.sum(axis=1)
    occupied = weights[weights > 0]
    assert occupied.max() <= 4 * np.median(occupied), (
        f"one column holds {occupied.max():.0f} against a median of "
        f"{np.median(occupied):.0f}; out-of-range samples are piling up"
    )


def test_a_trace_entirely_outside_the_window_draws_nothing():
    acc = make_accumulator(time_range=(0.4, 0.6))
    acc.add(np.linspace(0.8, 0.9, 50), np.zeros(50))
    assert not acc.image.any()
    assert acc.traces == 1, "the trace was still offered, so it should still be counted"


def test_decay_fades_without_clearing():
    acc = make_accumulator()
    t = np.linspace(0, 1, 200)
    acc.add(t, np.sin(2 * np.pi * t))
    before = acc.image.sum()
    acc.decay(0.5)
    assert acc.image.sum() == pytest.approx(before * 0.5)


def test_decay_rejects_a_factor_outside_zero_to_one():
    acc = make_accumulator()
    for bad in (-0.1, 1.1):
        with pytest.raises(ValueError, match="factor"):
            acc.decay(bad)


def test_clearing_resets_the_count_as_well_as_the_grid():
    acc = make_accumulator()
    t = np.linspace(0, 1, 100)
    acc.add(t, np.sin(t))
    acc.clear()
    assert acc.traces == 0
    assert not acc.image.any()


def test_normalised_peaks_at_one():
    acc = make_accumulator()
    t = np.linspace(0, 1, 200)
    acc.add(t, np.sin(2 * np.pi * t))
    assert acc.normalised().max() == pytest.approx(1.0)


def test_normalising_an_empty_accumulator_does_not_divide_by_zero():
    assert make_accumulator().normalised().max() == 0.0


def test_mismatched_input_lengths_are_refused():
    with pytest.raises(ValueError, match="times and"):
        make_accumulator().add([0.0, 1.0], [0.0])


def test_degenerate_geometry_is_refused():
    with pytest.raises(ValueError, match="at least one bin"):
        PersistenceAccumulator(time_bins=0)
    with pytest.raises(ValueError, match="increasing"):
        PersistenceAccumulator(time_range=(1.0, 0.0))


# -- waterfall ------------------------------------------------------------


def test_a_waterfall_fills_up_then_rolls():
    wf = WaterfallBuffer(depth=3, bins=4)
    for i in range(3):
        wf.add(np.full(4, float(i)))
    assert wf.rows == 3
    assert wf.image[0][0] == 0.0 and wf.image[-1][0] == 2.0

    wf.add(np.full(4, 3.0))
    assert wf.rows == 3, "depth must not grow"
    assert wf.image[0][0] == 1.0, "the oldest row should have been discarded"
    assert wf.image[-1][0] == 3.0, "the newest row should be last"


def test_a_new_waterfall_reports_no_rows():
    wf = WaterfallBuffer(depth=5, bins=8)
    assert wf.rows == 0
    assert np.all(np.isneginf(wf.image))


def test_clearing_empties_the_waterfall():
    wf = WaterfallBuffer(depth=3, bins=4)
    wf.add(np.zeros(4))
    wf.clear()
    assert wf.rows == 0
    assert np.all(np.isneginf(wf.image))


def test_a_row_of_the_wrong_length_is_refused_with_advice():
    """Silently stretching it would misalign the frequency axis."""
    wf = WaterfallBuffer(depth=3, bins=4)
    with pytest.raises(ValueError, match="resample or"):
        wf.add(np.zeros(8))


def test_degenerate_waterfall_geometry_is_refused():
    with pytest.raises(ValueError, match="at least one row"):
        WaterfallBuffer(depth=0, bins=4)
