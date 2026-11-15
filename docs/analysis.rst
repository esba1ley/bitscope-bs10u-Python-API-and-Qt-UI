Analysing a trace
=================

:mod:`bitscope.analysis` turns captured samples into spectra, frequency
estimates and the accumulators the live displays are built on. It is pure
:mod:`numpy` and free of Qt, so it is equally usable from a REPL.

.. code-block:: python

   from bitscope import Scope, spectrum, estimate_frequency

   with Scope.discover() as scope:      # or Scope(serial=...) with two units attached
       trace = scope.capture(duration_s=4e-3, volts=(-1, 4.5))["A"]

   freqs, db = spectrum(trace.volts, trace.sample_rate_hz)
   print(f"{estimate_frequency(trace.volts, trace.sample_rate_hz):.1f} Hz")

Spectra
-------

:func:`~bitscope.analysis.spectrum` gives a single-sided amplitude spectrum in
dB. The window's coherent gain is divided out, so a sinusoid reads at the same
amplitude whichever window you choose --- otherwise comparing two displays with
different windows would be meaningless.

:func:`~bitscope.analysis.psd` averages overlapping segments by Welch's method.
It trades frequency resolution for variance, which is what makes a noise floor
readable where a single FFT is too ragged to judge.

.. note::

   Welch is implemented here in numpy rather than taken from
   ``scipy.signal``. Importing scipy would make it a runtime dependency of the
   **headless driver** for the sake of one function; the driver's dependencies
   stay ``pyserial`` and ``numpy``.

.. figure:: _static/analysis_spectra.png
   :alt: A single FFT and a Welch PSD of the same 1 kHz capture, side by side
   :width: 100%

   The same capture through both functions. The single FFT resolves every
   harmonic but its noise floor swings tens of dB between adjacent bins; Welch
   averages that into a floor a number can be read off, and pays for it in
   resolution --- which is why its higher harmonics merge into the skirt of the
   fundamental. Neither is better; they answer different questions.

Removing the baseline
---------------------

Every frequency-domain function here removes the record's **mean** before
transforming, and does so by default. A bias is not a signal, but an FFT cannot
tell the difference: multiplied by the analysis window it becomes energy spread
across the low-frequency bins, not just bin zero, so dropping the DC bin
afterwards removes the spike and leaves the skirt.

On this instrument the effect is large. The generator is unipolar and the front
end has an offset, so a capture sits around 1.65 V. Measured on a real capture:

.. list-table::
   :header-rows: 1
   :widths: 30 20 20

   * - ``baseline``
     - DC bin
     - First bin
   * - ``"none"``
     - 0.0 dB
     - −6.0 dB
   * - ``"constant"`` (default)
     - −94 dB
     - −91 dB

:func:`~bitscope.analysis.psd` removes the mean from **each Welch segment**
rather than once over the record, which is what makes it robust to a baseline
that wanders slowly compared with a segment.

.. warning::

   ``baseline="linear"`` --- what MATLAB's ``detrend`` does by default --- is
   usually the *wrong* choice here, and the penalty is large. A straight line
   fitted to a sinusoid generally has a non-zero slope, because it is fitting
   the waveform rather than a trend. Subtracting it injects a ramp that was
   never there, and a ramp is broadband low-frequency energy.

   Measured on a coherently sampled 1 kHz sine, the fitted slope came to
   −79 mV across the record and the first five bins went from **−147 dB** with
   ``"constant"`` to **−61 dB** with ``"linear"``. The damage is worst exactly
   where the result was otherwise best.

   It is offered because it genuinely wins when the baseline wanders --- a
   thermal drift across a long capture. For anything periodic, leave it alone.

Resolution, and what cannot buy it
----------------------------------

Frequency resolution is **1/duration**. It depends on how long the capture
lasts and on nothing else --- not on the sample count, which sets the span
instead. A 5 ms window gives 200 Hz bins whatever the sample rate; to resolve
finer, capture for longer.

:func:`~bitscope.analysis.spectrum` takes a ``pad`` factor that zero-pads the
record, giving that many times as many points. It **interpolates between bins
and adds no resolution**: two tones closer together than one bin stay one peak
however finely the space between bins is drawn, and there is a test asserting
exactly that. What it buys is a legible curve instead of a blocky one, which is
what a spectrum analyser's display has always done.

Putting a spectrum on a logarithmic axis
----------------------------------------

An FFT produces bins evenly spaced in frequency. Drawing those columns against
a logarithmic axis without resampling places every one of them wrongly --- the
same error as rendering a spectrogram with ``imshow`` on a log axis, which looks
entirely plausible and is not. A *line* plot is safe, because each point carries
its own x; an **image** is not, because its columns are uniform by construction.

:func:`~bitscope.analysis.log_resample` therefore resamples a linear spectrum
onto log-spaced columns, which is what the waterfall draws. Two regimes meet in
one grid:

- **Low** in the band the grid is finer than the bins, so cells fall between
  bins and are filled by interpolation.
- **High** in the band many bins fall in one cell, so the cell takes their
  **maximum** rather than their mean.

The maximum matters. Averaging would bury a narrow line among its quiet
neighbours, which is the one thing a spectrum display must not do; taking the
peak is what a spectrum analyser's peak-hold detector does. Measured: a −20 dB
tone at 50 kHz, where roughly forty bins share a cell, survives at −20 dB.

Frequency and shape
-------------------

:func:`~bitscope.analysis.estimate_frequency` interpolates a parabola through
the FFT peak, recovering a fraction of a bin --- a bare ``argmax`` resolves only
to the bin spacing, which is too coarse for a readout on a short record.

:func:`~bitscope.analysis.fit_sinusoid` fits amplitude, phase and offset at a
known frequency in a single linear solve, with no initial guess.

:func:`~bitscope.analysis.harmonics` returns harmonic levels relative to the
fundamental. A harmonic signature identifies a waveform's shape independently of
phase, gain and offset: a sawtooth has every harmonic at 1/*n*, a square has odd
harmonics at 1/*n*, a triangle odd harmonics at 1/*n*\ :sup:`2`. See
:doc:`generator` for the measured signatures of this instrument.

Accumulators
------------

Two classes build a picture up over many captures, which is how behaviour that
no single trace shows becomes visible.

:class:`~bitscope.analysis.PersistenceAccumulator` accumulates a density
histogram of many triggered captures. Brightness is how *often* the signal took
a path, so jitter, noise and rare excursions read directly.

.. code-block:: python

   from bitscope.analysis import PersistenceAccumulator

   acc = PersistenceAccumulator(
       time_bins=500, volt_bins=400,
       time_range=(-1e-3, 3e-3), volt_range=(-1.0, 4.5),
   )
   for _ in range(200):
       trace = scope.capture(duration_s=4e-3, volts=(-1, 4.5))["A"]
       acc.add(trace.seconds, trace.volts)
       acc.decay(0.98)          # fade older traces
   image = acc.normalised()

Consecutive samples are **joined**, not plotted as points, and joined on *both*
axes. A fast edge crossing many voltage bins between two samples would otherwise
appear as a gap; and once the grid is finer than the sample rate --- which is
what zooming in produces --- drawing each pair as a vertical bar in the earlier
sample's column would break the trace into stripes. Each pair is therefore drawn
as a straight segment.

The two axes are also treated differently at the edges, which is deliberate. A
sample outside the **voltage** range is clipped to the boundary, because a
signal that left the top of the view really did go there. A sample outside the
**time** range is dropped, because it is evidence about a moment the view does
not cover; crediting it to the edge column would invent measurements that were
never taken there.

Rendering: lines, not a heatmap
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The accumulator produces a density grid, but the live display draws each capture
as a **line at low opacity** instead. Both make brightness mean frequency of
occurrence. The line overlay keeps every capture continuous at any zoom, with no
dependence on how the grid resolution compares with the sample rate, and it is
what the figure below uses.

.. figure:: _static/analysis_persistence.png
   :alt: One capture, 120 overlaid at low opacity, and the same overlay zoomed
   :width: 100%

   120 captures with the generator dithered by |plusmn| 5 % in both frequency
   and amplitude. A single capture says nothing about either. Overlaid, the
   traces agree at the trigger and fan out with time from it --- the signature
   of a frequency error, which is a phase error that accumulates --- while the
   amplitude dither appears as a vertical spread that does *not* grow along the
   window. The two are separable by eye only because many captures are shown at
   once.

.. |plusmn| unicode:: U+000B1

:class:`~bitscope.analysis.WaterfallBuffer` keeps a rolling stack of spectra for
watching one evolve. It refuses a row of the wrong length rather than stretching
it, since that would silently misalign the frequency axis against the rows
already stored.

.. figure:: _static/analysis_waterfall.png
   :alt: Ninety stacked spectra as the generator sweeps from 400 Hz to 12 kHz
   :width: 100%

   Ninety captures as the generator sweeps 400 Hz to 12 kHz, one spectrum per
   row. The fundamental tracks the generator and its harmonics sweep alongside
   at 2x, 3x and so on. Nothing folds: Nyquist is 125 kHz here, so even the
   tenth harmonic of 12 kHz is still in band. The smear at bottom left is
   leakage from the generator's large DC term, which a 125 Hz bin cannot
   separate from a 400 Hz tone.

.. note::

   Plotting a waterfall on a logarithmic frequency axis needs matplotlib's
   ``pcolormesh``, not ``imshow``. ``imshow`` spaces its columns uniformly
   between the extents it is given, so on a log axis the linear FFT bins are
   drawn as though they were log-spaced and every ridge lands at the wrong
   frequency. The error is easy to miss because the image still looks like a
   spectrogram.

The figures on this page are generated by ``spike/plot_analysis.py`` against a
real instrument with the generator jumpered to channel B.
