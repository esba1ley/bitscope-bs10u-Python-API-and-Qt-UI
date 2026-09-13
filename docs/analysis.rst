Analysing a trace
=================

:mod:`bitscope.analysis` turns captured samples into spectra, frequency
estimates and the accumulators the live displays are built on. It is pure
:mod:`numpy` and free of Qt, so it is equally usable from a REPL.

.. code-block:: python

   from bitscope import Scope, spectrum, estimate_frequency

   with Scope.discover() as scope:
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
