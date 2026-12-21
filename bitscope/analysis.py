"""Signal analysis for captured traces.

Pure :mod:`numpy`, deliberately free of Qt and of ``scipy``. This module sits
in the core package rather than inside the GUI, for three reasons: it is the
part worth testing hard, it is useful from a REPL without a display, and
keeping it separate stops analysis logic accreting inside widgets.

Avoiding scipy is a dependency decision, not an oversight. ``scipy.signal.welch``
would do the job, but importing it here would make scipy a runtime dependency of
the **headless driver** for the sake of one function. Welch averaging is short
enough to own.

Two accumulators are provided for displays that build up over many captures:

:class:`PersistenceAccumulator`
    A density histogram of many triggered captures, which is how the stochastic
    behaviour of a signal --- jitter, noise, rare excursions --- becomes
    visible.
:class:`WaterfallBuffer`
    A rolling stack of spectra, for watching a spectrum evolve.
"""

from __future__ import annotations

import numpy as np

#: Windows this module knows how to build, by name.
WINDOWS = ("hann", "hamming", "blackman", "rectangular")

#: Floor applied before taking a logarithm, so silence yields a large negative
#: number rather than ``-inf`` and poisoning every downstream calculation.
_FLOOR = 1e-20


#: How to remove a baseline before transforming. ``"constant"`` subtracts the
#: mean, ``"linear"`` subtracts a least-squares straight line, ``"none"`` leaves
#: the record alone. The names match MATLAB's ``detrend``.
DETRENDS = ("constant", "linear", "none")


def detrend(samples, method: str = "constant") -> np.ndarray:
    """Remove a baseline from a record before frequency analysis.

    A bias is not a signal, but an FFT cannot tell the difference: multiplied
    by the analysis window it becomes energy spread across the low-frequency
    bins, not just bin zero. Dropping the DC bin afterwards removes the spike
    and leaves the skirt. On this instrument the effect is large --- the
    generator is unipolar and the front end has an offset, so a capture sits
    around 1.65 V --- and leaving it in puts DC at 0 dB and its first
    neighbour at -6 dB, swamping everything real.

    Parameters
    ----------
    samples : array_like
        The record.
    method : str
        One of :data:`DETRENDS`. ``"constant"`` removes the mean and is the
        default everywhere. ``"linear"`` also removes a straight-line drift,
        which a mean cannot.

    Warning
    -------
    ``"linear"`` is usually the wrong choice for an oscillating signal, and the
    penalty is large. A straight line fitted to a sinusoid generally has a
    non-zero slope --- it is fitting the *waveform*, not a trend --- so
    subtracting it injects a ramp that was never there, and a ramp is broadband
    low-frequency energy.

    Measured, on a clean 1 kHz sine sampled coherently (a whole number of
    cycles, so leakage is otherwise negligible), the fitted slope came to
    -79 mV across the record and the first five bins went from **-147 dB** with
    ``"constant"`` to **-61 dB** with ``"linear"``. On a real capture from this
    instrument the same comparison gave -95 dB against -55 dB.

    Use it when the baseline genuinely wanders --- a thermal drift over a long
    capture --- where it does win. For anything periodic, which is most of what
    an oscilloscope sees, leave it alone.

    Returns
    -------
    numpy.ndarray
        The record with its baseline removed.

    Raises
    ------
    ValueError
        If *method* is not one of :data:`DETRENDS`.
    """
    values = np.asarray(samples, dtype=float)
    if method == "none":
        return values
    if method == "constant":
        return values - values.mean()
    if method == "linear":
        if values.size < 2:
            return values - values.mean() if values.size else values
        index = np.arange(values.size, dtype=float)
        slope, intercept = np.polyfit(index, values, 1)
        return values - (slope * index + intercept)
    raise ValueError(f"unknown detrend {method!r}; expected one of {DETRENDS}")


def log_resample(frequencies, levels, low_hz: float, high_hz: float, columns: int = 512):
    r"""Resample a linear spectrum onto a logarithmically spaced grid.

    An FFT produces bins evenly spaced in frequency. Drawing those columns
    against a logarithmic axis without resampling places every one of them
    wrongly --- the same error as rendering a spectrogram with ``imshow`` on a
    log axis, which looks entirely plausible and is not. A rolling display that
    wants a log frequency axis therefore has to be given log-spaced columns.

    Two regimes meet in one grid, and each needs different treatment:

    **Below** the crossover the log grid is finer than the bins, so cells fall
    between bins and are filled by interpolation. **Above** it the grid is
    coarser and many bins fall in one cell, so the cell takes their **maximum**
    rather than their mean. Averaging would bury a narrow peak among its
    neighbours, which is exactly the thing a spectrum display exists to show;
    taking the maximum is what a spectrum analyser's peak-hold detector does.

    Parameters
    ----------
    frequencies : array_like
        Bin frequencies, ascending, as returned by :func:`spectrum`.
    levels : array_like
        One value per bin, typically in dB.
    low_hz, high_hz : float
        Range to cover. Both must be positive --- zero has no place on a
        logarithmic axis --- and *low_hz* must be below *high_hz*.
    columns : int
        Output width.

    Returns
    -------
    tuple of numpy.ndarray
        ``(grid_hz, resampled)``, both of length *columns*. ``grid_hz`` holds
        the geometric centres of the cells.

    Raises
    ------
    ValueError
        If the range is not positive and increasing, or *columns* is below one.
    """
    bins = np.asarray(frequencies, dtype=float)
    values = np.asarray(levels, dtype=float)
    if bins.size != values.size:
        raise ValueError(f"got {bins.size} frequencies and {values.size} levels")
    if not 0 < low_hz < high_hz:
        raise ValueError(f"need 0 < low_hz < high_hz, got {low_hz}..{high_hz}")
    if columns < 1:
        raise ValueError(f"columns must be at least 1, got {columns}")

    edges = np.geomspace(low_hz, high_hz, columns + 1)
    centres = np.sqrt(edges[:-1] * edges[1:])
    out = np.full(columns, -np.inf)

    # Peak-hold: every bin lands in exactly one cell, and the cell keeps the
    # largest thing that landed in it.
    inside = (bins >= edges[0]) & (bins <= edges[-1])
    if inside.any():
        cell = np.clip(np.searchsorted(edges, bins[inside], side="right") - 1, 0, columns - 1)
        np.maximum.at(out, cell, values[inside])

    # Cells no bin reached are between bins, so interpolate them.
    empty = np.isneginf(out)
    if empty.any():
        out[empty] = np.interp(centres[empty], bins, values)
    return centres, out


def window_of(name: str, length: int) -> np.ndarray:
    """Return a window of the given name and length.

    Parameters
    ----------
    name : str
        One of :data:`WINDOWS`.
    length : int
        Number of points.

    Returns
    -------
    numpy.ndarray

    Raises
    ------
    ValueError
        If the name is not recognised.
    """
    if name == "rectangular":
        return np.ones(length)
    try:
        return {"hann": np.hanning, "hamming": np.hamming, "blackman": np.blackman}[name](
            length
        )
    except KeyError:
        raise ValueError(f"unknown window {name!r}; expected one of {WINDOWS}") from None


def spectrum(
    samples,
    sample_rate: float,
    window: str = "hann",
    reference: float | None = None,
    baseline: str = "constant",
    pad: int = 1,
) -> tuple[np.ndarray, np.ndarray]:
    """Single-sided amplitude spectrum, in dB.

    The window's coherent gain is divided out, so a sinusoid of amplitude *A*
    reads as *A* regardless of which window is used.

    Parameters
    ----------
    samples : array_like
        Time-domain samples. The mean is removed first, so a DC offset does not
        dominate the display.
    sample_rate : float
        Samples per second.
    window : str
        Window name; see :data:`WINDOWS`.
    reference : float, optional
        Amplitude corresponding to 0 dB. Defaults to the largest component
        present, giving a display relative to the strongest signal.

    baseline : str
        Baseline removed before transforming; see :func:`detrend`. The default
        subtracts the mean, without which a 1.65 V offset puts DC at 0 dB and
        its neighbour at -6 dB.
    pad : int
        Zero-pad the record by this factor before transforming, giving that
        many times as many points. It **interpolates between bins and adds no
        resolution** --- bin spacing is 1/duration and only a longer capture
        improves it --- but it makes a sparse spectrum legible instead of blocky.

    Returns
    -------
    tuple of numpy.ndarray
        ``(frequencies_hz, magnitudes_db)``.

    Raises
    ------
    ValueError
        If fewer than two samples are given, or *pad* is less than one.
    """
    values = np.asarray(samples, dtype=float)
    if values.size < 2:
        raise ValueError("need at least two samples")
    centred = detrend(values, baseline)
    weights = window_of(window, len(centred))
    if pad < 1:
        raise ValueError(f"pad must be at least 1, got {pad}")
    # Zero-padding interpolates *between* bins. It does not add resolution:
    # that is fixed at 1/duration by the record itself, and the only way to
    # improve it is to capture for longer. What it buys is a smoother curve,
    # which is what a spectrum analyser's display has always done.
    length = len(centred) * int(pad)
    magnitude = np.abs(np.fft.rfft(centred * weights, n=length)) / (weights.sum() / 2)
    frequencies = np.fft.rfftfreq(length, 1.0 / sample_rate)
    scale = magnitude.max() if reference is None else reference
    return frequencies, 20 * np.log10(np.maximum(magnitude, _FLOOR) / max(scale, _FLOOR))


def psd(
    samples,
    sample_rate: float,
    segment: int = 1024,
    overlap: float = 0.5,
    window: str = "hann",
    baseline: str = "constant",
) -> tuple[np.ndarray, np.ndarray]:
    """Power spectral density by Welch's method, in dB relative to the peak.

    Splits the record into overlapping windowed segments and averages their
    periodograms. Trades frequency resolution for variance, which is what makes
    a noise floor readable where a single FFT is too ragged to judge.

    Parameters
    ----------
    samples : array_like
        Time-domain samples.
    sample_rate : float
        Samples per second.
    segment : int
        Samples per segment. Clamped to the record length.
    overlap : float
        Fraction of a segment shared with the next, 0 to just under 1.
    window : str
        Window name; see :data:`WINDOWS`.

    baseline : str
        Baseline removed before transforming; see :func:`detrend`. The default
        subtracts the mean, without which a 1.65 V offset puts DC at 0 dB and
        its neighbour at -6 dB.

    Returns
    -------
    tuple of numpy.ndarray
        ``(frequencies_hz, power_db)``.
    """
    values = np.asarray(samples, dtype=float)
    if values.size < 2:
        raise ValueError("need at least two samples")
    if not 0.0 <= overlap < 1.0:
        raise ValueError(f"overlap must be in [0, 1), got {overlap}")

    size = min(int(segment), values.size)
    step = max(1, int(size * (1.0 - overlap)))
    weights = window_of(window, size)
    # Welch's normalisation: the window's power, not its amplitude.
    norm = sample_rate * np.sum(weights**2)

    starts = range(0, values.size - size + 1, step)
    accumulated = np.zeros(size // 2 + 1)
    count = 0
    for start in starts:
        block = values[start : start + size]
        # Per segment, not once over the record: that is what makes Welch
        # robust to a baseline that moves slowly compared with a segment.
        block = detrend(block, baseline)
        power = np.abs(np.fft.rfft(block * weights)) ** 2 / norm
        # One-sided: everything but DC and Nyquist carries its mirror image too.
        power[1:-1] *= 2
        accumulated += power
        count += 1

    averaged = accumulated / max(count, 1)
    frequencies = np.fft.rfftfreq(size, 1.0 / sample_rate)
    peak = averaged.max()
    return frequencies, 10 * np.log10(np.maximum(averaged, _FLOOR) / max(peak, _FLOOR))


def estimate_frequency(
    samples, sample_rate: float, window: str = "hann", baseline: str = "constant"
) -> float:
    """Estimate the dominant frequency, interpolating between FFT bins.

    A bare ``argmax`` resolves only to the bin spacing. Fitting a parabola
    through the peak and its neighbours recovers a fraction of a bin, which
    matters for a frequency readout on a short record.

    Parameters
    ----------
    samples : array_like
        Time-domain samples.
    sample_rate : float
        Samples per second.
    window : str
        Window name; see :data:`WINDOWS`.

    baseline : str
        Baseline removed before transforming; see :func:`detrend`. The default
        subtracts the mean, without which a 1.65 V offset puts DC at 0 dB and
        its neighbour at -6 dB.

    Returns
    -------
    float
        Frequency in hertz, or ``0.0`` if the record has no usable peak.
    """
    values = np.asarray(samples, dtype=float)
    if values.size < 4:
        return 0.0
    centred = detrend(values, baseline)
    weights = window_of(window, len(centred))
    magnitude = np.abs(np.fft.rfft(centred * weights))
    if magnitude.size < 3 or not magnitude[1:].any():
        return 0.0

    peak = int(np.argmax(magnitude[1:]) + 1)
    offset = 0.0
    if 1 <= peak < magnitude.size - 1:
        left, middle, right = magnitude[peak - 1 : peak + 2]
        denominator = left - 2 * middle + right
        if denominator != 0:
            offset = 0.5 * (left - right) / denominator
            offset = float(np.clip(offset, -0.5, 0.5))
    return float((peak + offset) * sample_rate / len(centred))


def estimate_frequency_crossings(samples, sample_rate: float) -> float:
    """Estimate frequency from level crossings rather than from a spectral peak.

    :func:`estimate_frequency` interpolates a parabola through an FFT peak,
    which is *biased* by where the tone falls within a bin --- by up to a few
    hundred ppm, in a direction that repeating the capture cannot average away
    because it is not scatter. That is invisible in a live readout and fatal in
    a calibration constant derived from it.

    This estimator never forms a bin. It locates each rising crossing of the
    record's mid-level to sub-sample resolution by linear interpolation, then
    takes the period from a least-squares line through the crossing times
    against their ordinal. Fitting every crossing rather than differencing the
    first and last is what makes it usable on a square wave: an ideal edge
    carries no slope to interpolate, so each crossing is known only to within a
    sample, and only averaging recovers the accuracy. A constant interpolation
    offset --- which a square wave at an exact submultiple of the sample rate
    produces --- cancels out of a slope entirely.

    Prefer this for a clean periodic single-frequency signal, which is what a
    calibration reference is. Prefer :func:`estimate_frequency` for a noisy or
    multi-tone record, where a spectral peak is the more robust idea.

    Parameters
    ----------
    samples : array_like
        Time-domain samples.
    sample_rate : float
        Samples per second.

    Returns
    -------
    float
        Frequency in hertz, or ``0.0`` if the record holds fewer than two
        rising crossings to measure between.
    """
    values = np.asarray(samples, dtype=float)
    if values.size < 4:
        return 0.0

    # Percentiles rather than min/max, so one noise excursion cannot shift the
    # level that every crossing is then measured against.
    low, high = np.percentile(values, (5.0, 95.0))
    centred = values - 0.5 * (low + high)

    rising = np.flatnonzero((centred[:-1] < 0.0) & (centred[1:] >= 0.0))
    if rising.size < 2:
        return 0.0

    before = centred[rising]
    # Strictly positive: the pair straddles the level by construction.
    step = centred[rising + 1] - before
    crossings = (rising - before / step) / sample_rate

    ordinal = np.arange(crossings.size, dtype=float)
    period = float(np.polyfit(ordinal, crossings, 1)[0])
    if period <= 0.0:
        return 0.0
    return 1.0 / period


def fit_sinusoid(samples, sample_rate: float, frequency: float):
    """Least-squares fit of a sinusoid of known frequency.

    A sinusoid of any phase is ``a.sin(wt) + b.cos(wt) + c``, which is linear in
    its coefficients --- so amplitude, phase and offset come from one solve with
    no iteration and no initial guess.

    Parameters
    ----------
    samples : array_like
        Time-domain samples.
    sample_rate : float
        Samples per second.
    frequency : float
        Known frequency in hertz.

    Returns
    -------
    tuple
        ``(fitted, amplitude, phase_rad, offset)``, where ``fitted`` is the
        model evaluated at each sample.
    """
    values = np.asarray(samples, dtype=float)
    if values.size < 3:
        raise ValueError("need at least three samples")
    times = np.arange(values.size) / sample_rate
    omega = 2 * np.pi * frequency
    design = np.column_stack(
        [np.sin(omega * times), np.cos(omega * times), np.ones_like(times)]
    )
    (a, b, c), *_ = np.linalg.lstsq(design, values, rcond=None)
    return (
        design @ np.array([a, b, c]),
        float(np.hypot(a, b)),
        float(np.arctan2(b, a)),
        float(c),
    )


def harmonics(
    samples,
    sample_rate: float,
    fundamental: float,
    count: int = 7,
    tolerance_hz: float = 30.0,
    baseline: str = "constant",
) -> dict[int, float]:
    """Harmonic levels relative to the fundamental, in dB.

    A harmonic signature identifies a waveform's shape independently of phase,
    gain and offset --- a sawtooth has every harmonic falling as 1/n, a square
    has odd harmonics at 1/n, a triangle odd harmonics at 1/n squared.

    Parameters
    ----------
    samples : array_like
        Time-domain samples.
    sample_rate : float
        Samples per second.
    fundamental : float
        Fundamental frequency in hertz.
    count : int
        Highest harmonic order to report.
    tolerance_hz : float
        Half-width of the band searched around each harmonic.

    baseline : str
        Baseline removed before transforming; see :func:`detrend`. The default
        subtracts the mean, without which a 1.65 V offset puts DC at 0 dB and
        its neighbour at -6 dB.

    Returns
    -------
    dict of int to float
        Order to level in dB, for orders 2 to ``count``.
    """
    if fundamental <= 0:
        raise ValueError(f"fundamental must be positive, got {fundamental}")
    values = np.asarray(samples, dtype=float)
    centred = detrend(values, baseline)
    weights = window_of("hann", len(centred))
    magnitude = np.abs(np.fft.rfft(centred * weights))
    frequencies = np.fft.rfftfreq(len(centred), 1.0 / sample_rate)

    def level(target: float) -> float:
        band = np.abs(frequencies - target) < tolerance_hz
        return float(magnitude[band].max()) if band.any() else _FLOOR

    base = max(level(fundamental), _FLOOR)
    return {
        order: 20 * np.log10(max(level(order * fundamental), _FLOOR) / base)
        for order in range(2, count + 1)
    }


class PersistenceAccumulator:
    """A density histogram of many traces, for a persistence display.

    Overlaying captures as separate lines gets slow and tells you little about
    how *often* the signal takes a path. Accumulating a 2D histogram instead
    makes frequency of occurrence the brightness, so jitter and rare excursions
    read directly.

    Consecutive samples are joined rather than plotted as points: a fast edge
    crossing many voltage bins between two samples would otherwise appear as a
    gap. Each pair is drawn as a straight segment, on both axes --- so the
    display stays connected whether the grid is coarser than the sample rate
    (several samples per column) or finer than it (several columns per sample,
    which is what zooming in produces).

    Parameters
    ----------
    time_bins, volt_bins : int
        Grid resolution.
    time_range, volt_range : tuple of float
        Axis extents, as ``(low, high)``.
    """

    def __init__(
        self,
        time_bins: int = 500,
        volt_bins: int = 400,
        time_range: tuple[float, float] = (0.0, 1.0),
        volt_range: tuple[float, float] = (0.0, 1.0),
    ):
        if time_bins < 1 or volt_bins < 1:
            raise ValueError("need at least one bin on each axis")
        if time_range[1] <= time_range[0] or volt_range[1] <= volt_range[0]:
            raise ValueError("ranges must be increasing")
        self.time_bins = int(time_bins)
        self.volt_bins = int(volt_bins)
        self.time_range = (float(time_range[0]), float(time_range[1]))
        self.volt_range = (float(volt_range[0]), float(volt_range[1]))
        self._grid = np.zeros((self.time_bins, self.volt_bins), dtype=float)
        self.traces = 0

    def clear(self) -> None:
        """Discard everything accumulated so far."""
        self._grid[:] = 0.0
        self.traces = 0

    def decay(self, factor: float) -> None:
        """Fade what is already there, so old traces lose weight over time.

        Parameters
        ----------
        factor : float
            Multiplier in [0, 1]. 1 never forgets; 0 is equivalent to
            :meth:`clear`.
        """
        if not 0.0 <= factor <= 1.0:
            raise ValueError(f"factor must be in [0, 1], got {factor}")
        self._grid *= factor

    def add(self, seconds, volts) -> None:
        """Accumulate one trace.

        Parameters
        ----------
        seconds, volts : array_like
            Sample times and values.

        Notes
        -----
        The two axes are treated differently, deliberately.

        A sample **outside the voltage range** is clipped to the edge, because
        a signal that leaves the top of the view really did go there and a
        pile-up at the boundary is the honest display, as on any scope.

        A sample **outside the time range** is dropped, because it is evidence
        about a moment the view does not cover. Clipping it instead would
        credit the edge columns with samples that never occurred there --- and
        since :meth:`normalised` divides by the grid maximum, a trace much
        longer than the window would bury its own in-range data. Viewing a
        2 ms trace through an 80 us window put 96 % of the samples in two
        columns and rendered everything real at under 1 % brightness.
        """
        times = np.asarray(seconds, dtype=float)
        values = np.asarray(volts, dtype=float)
        if times.size != values.size:
            raise ValueError(f"got {times.size} times and {values.size} values")
        if times.size < 2:
            return

        t0, t1 = self.time_range
        v0, v1 = self.volt_range
        # Only used to size the subdivision below; the bins actually written
        # are computed from the subdivided points.
        columns = np.clip(
            ((times - t0) / (t1 - t0) * self.time_bins).astype(int), 0, self.time_bins - 1
        )

        # A span is drawn only where both of its samples lie inside the time
        # window. See the note above on why time is not clipped the way volts
        # are.
        visible = (times >= t0) & (times <= t1)
        spans = visible[:-1] & visible[1:]
        if not spans.any():
            self.traces += 1
            return
        starts = np.flatnonzero(spans)

        # Subdivide any span that crosses more than one column, so the segment
        # is drawn as a line on both axes rather than as a vertical bar in the
        # earlier sample's column. Without this, zooming in far enough that the
        # grid outresolves the sample rate breaks the trace into stripes.
        stride = int(np.abs(columns[starts + 1] - columns[starts]).max())
        steps = max(1, min(stride, self.time_bins))
        fraction = np.arange(steps + 1, dtype=float) / steps
        head, tail = times[starts, None], times[starts + 1, None]
        sub_times = head + (tail - head) * fraction
        head, tail = values[starts, None], values[starts + 1, None]
        sub_values = head + (tail - head) * fraction

        sub_columns = np.clip(
            ((sub_times - t0) / (t1 - t0) * self.time_bins).astype(int), 0, self.time_bins - 1
        )
        sub_rows = np.clip(
            ((sub_values - v0) / (v1 - v0) * self.volt_bins).astype(int), 0, self.volt_bins - 1
        )

        # Fill between consecutive samples. Marking the span's ends in a
        # difference array and taking a cumulative sum fills every column in one
        # pass, rather than looping over spans of varying length.
        left = sub_columns[:, :-1].ravel()
        low = np.minimum(sub_rows[:, :-1], sub_rows[:, 1:]).ravel()
        high = np.maximum(sub_rows[:, :-1], sub_rows[:, 1:]).ravel()
        edges = np.zeros((self.time_bins, self.volt_bins + 1), dtype=float)
        np.add.at(edges, (left, low), 1.0)
        np.add.at(edges, (left, high + 1), -1.0)
        self._grid += np.cumsum(edges, axis=1)[:, : self.volt_bins]
        self.traces += 1

    @property
    def image(self) -> np.ndarray:
        """The accumulated grid, indexed ``[time, volts]``."""
        return self._grid

    def normalised(self) -> np.ndarray:
        """Return the grid scaled to [0, 1], or zeros if nothing has been added."""
        peak = self._grid.max()
        return self._grid / peak if peak > 0 else self._grid.copy()


class WaterfallBuffer:
    """A rolling stack of spectra, newest last.

    Parameters
    ----------
    depth : int
        Number of spectra retained.
    bins : int
        Length of each spectrum.
    """

    def __init__(self, depth: int = 200, bins: int = 512):
        if depth < 1 or bins < 1:
            raise ValueError("need at least one row and one bin")
        self.depth = int(depth)
        self.bins = int(bins)
        self._grid = np.full((self.depth, self.bins), -np.inf, dtype=float)
        self._next = 0
        self.rows = 0

    def clear(self) -> None:
        """Discard every stored spectrum."""
        self._grid[:] = -np.inf
        self._next = 0
        self.rows = 0

    def add(self, row) -> None:
        """Append one spectrum, discarding the oldest if full.

        Parameters
        ----------
        row : array_like
            A spectrum of exactly ``bins`` values. Resample before calling
            if the FFT length changed --- silently stretching it would misalign
            the frequency axis against the rows already stored.
        """
        values = np.asarray(row, dtype=float)
        if values.size != self.bins:
            raise ValueError(
                f"expected {self.bins} bins, got {values.size}; resample or "
                "rebuild the buffer when the FFT length changes"
            )
        # A ring buffer, so adding a row stays O(bins) rather than shifting the
        # whole grid every capture.
        self._grid[self._next] = values
        self._next = (self._next + 1) % self.depth
        self.rows = min(self.rows + 1, self.depth)

    @property
    def image(self) -> np.ndarray:
        """The stack in time order, oldest first, indexed ``[row, bin]``."""
        return np.roll(self._grid, -self._next, axis=0)
