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

Consecutive samples are **joined**, not plotted as points. A fast edge crossing
many voltage bins between two samples would otherwise appear as a gap, and the
display would misrepresent the signal as discontinuous.

:class:`~bitscope.analysis.WaterfallBuffer` keeps a rolling stack of spectra for
watching one evolve. It refuses a row of the wrong length rather than stretching
it, since that would silently misalign the frequency axis against the rows
already stored.
