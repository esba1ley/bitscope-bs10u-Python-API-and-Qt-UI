Generating signals
==================

The BS10U has a built-in waveform generator on its own header pin. This driver
builds it out only as far as producing known signals for testing; it is not a
user-facing feature until v1.1 (D-0009). It is, however, the first part of the
driver that makes the device **drive a pin**, so enabling it is always explicit
rather than a side effect of something else.

Limits worth knowing first
--------------------------

.. warning::

   **The output is unipolar, 0 to +3.3 V.** It cannot produce a waveform
   symmetric about 0 V. Across every level and offset combination tested,
   nothing went below −0.002 V — the board is USB-powered from a single +3.3 V
   rail with no negative supply.

   Note the asymmetry with the input, which *can* see negative voltages. An
   external series capacitor will AC-couple the output to ±1.65 V about ground,
   at the cost of low-frequency droop.

.. warning::

   **The frequency ceiling is roughly 24 kHz by default**, and about 120 kHz at
   best. It is set by ``primary_clock / awg_minimum_clock / min_samples``, and
   ``awg_minimum_clock`` is 33. Lower ``min_samples`` to go higher, at the cost
   of a coarser reconstructed waveform.

   This is three orders of magnitude below the instrument's 100 MHz analog
   bandwidth, so the generator cannot exercise most of the input's range.

What the shapes look like
-------------------------

Every shape, captured in loopback at 1 kHz and overlaid on the shape requested:

.. figure:: _static/phase3_waveforms.png
   :alt: Eight generator shapes, measured against their reference shapes
   :width: 100%

   Built-in and custom shapes. Amplitude is normalised and phase aligned by
   cross-correlation, because Phase 3 yields counts rather than volts and these
   plots are about shape.

Shape error, as RMS deviation from the reference in percent of span:

.. list-table::
   :header-rows: 1
   :widths: 70 30

   * - Shape
     - Error
   * - ``custom triangle_table()``
     - 0.26 %
   * - built-in ``TRIANGLE``
     - 0.34 %
   * - ``custom triangle_table(symmetry=0.2)``
     - 0.36 %
   * - built-in ``SINE``
     - 0.75 %
   * - ``custom sawtooth_table()``
     - 1.59 %
   * - built-in ``SQUARE``
     - 2.98 %
   * - ``custom square_table(duty=0.25)``
     - 3.49 %

The square and sawtooth figures are not distortion in any useful sense: their
error sits entirely at the discontinuities, where a real output stage cannot
slew instantaneously. Continuous shapes come in under 1 %, and a written
triangle beats the device's own built-in one.

``EXPONENTIAL``, which has no documented definition anywhere in the surviving
vendor material, turns out to be a **fast decay followed by a slow exponential
recovery** --- visible in the figure. It is plotted measured-only, since there
is no reference to compare it against.

Built-in shapes
---------------

The device synthesises four shapes itself, selected by
:class:`~bitscope.generator.Waveform`: ``SINE``, ``TRIANGLE``, ``EXPONENTIAL``
and ``SQUARE``.

.. code-block:: python

   from bitscope import SerialLink, Transport, VirtualMachine, Waveform
   from bitscope.generator import start_waveform, stop_waveform

   vm = VirtualMachine(Transport(SerialLink("/dev/cu.usbserial-<serial>")))
   vm.reset()

   plan = start_waveform(vm, 1000.0, Waveform.SINE, low_v=0.0, high_v=3.3)
   print(plan.actual_frequency_hz)   # may differ slightly from the request
   ...
   stop_waveform(vm)

.. warning::

   **Always stop the generator, and never assume it is stopped.** Register
   state is volatile RAM that survives a host disconnect --- only a USB power
   cycle clears it --- so a generator left running keeps driving its pin into
   the next session, and into whatever is connected next. A freshly opened
   :class:`~bitscope.scope.Scope` reports ``generator_running`` as ``False``
   because it has not been told otherwise, not because it has checked.

   **A stopped generator is not at 0 V.** Stopping it freezes the output at
   whatever sample it had reached, which may be the top of the waveform, so
   its pin can sit at 3.3 V until the generator is next started.

   If your program displays or depends on the generator's state, **write that
   state on startup** rather than inferring it. This is the same rule that
   applies to registers generally: ``!`` resynchronises framing and clears
   nothing.

.. note::

   :func:`~bitscope.generator.stop_waveform` halts the **clock generator** as
   well as clearing the output enable. Clearing the enable alone leaves the
   buffer still being clocked out to the pin and the output continues at full
   amplitude --- measured unchanged at 3.298 V peak-to-peak. This was a real
   defect in this driver until 2026-09-13, and it went unnoticed because the
   test that was supposed to catch it asserted a bookkeeping flag rather than
   measuring the pin.

The device emits whole cycles from a fixed-size buffer clocked by an integer
divider, so only certain frequencies are exactly representable.
:func:`~bitscope.generator.plan_waveform` searches for an exact solution and
otherwise returns the nearest within a tolerance. Always use the returned
``actual_frequency_hz`` rather than what you asked for.

Custom wavetables
-----------------

Anything the device cannot synthesise — a sawtooth, a sum of tones, an
arbitrary shape — is written as an explicit table of 1024 values in [0, 1)
describing **one period**. Pass a sequence instead of a
:class:`~bitscope.generator.Waveform`.

Builders are provided for the common cases:

.. autosummary::
   :nosignatures:

   ~bitscope.generator.sine_table
   ~bitscope.generator.triangle_table
   ~bitscope.generator.sawtooth_table
   ~bitscope.generator.square_table
   ~bitscope.generator.tone_sum_table

.. code-block:: python

   from bitscope.generator import sawtooth_table, start_waveform

   start_waveform(vm, 1000.0, sawtooth_table(), low_v=0.0, high_v=3.3)

There is no built-in sawtooth, so it is the clearest demonstration of why the
custom path exists — and the most useful shape for exercising a signal chain,
because unlike triangle and square it contains *even* harmonics as well as odd.

Superimposed tones
------------------

A wavetable holds one period that is then repeated, so a sum of tones has to be
periodic. The period is the **greatest common divisor** of the tone
frequencies, and that divisor is the frequency the generator must be driven at.
:func:`~bitscope.generator.tone_sum_table` works this out and returns both.

.. code-block:: python

   from bitscope.generator import start_waveform, tone_sum_table

   fundamental, table = tone_sum_table([1000, 1500, 225])
   # fundamental == 25: the table holds 40, 60 and 9 cycles respectively
   start_waveform(vm, fundamental, table, low_v=0.0, high_v=3.3, min_samples=10)

The divisor can be inconveniently small. ``[1000, 1500]`` gives 500 Hz and a
comfortable 2 and 3 cycles in the table, but adding 225 Hz drops it to 25 Hz,
which forces 60 cycles of the 1.5 kHz component into 1024 points — about 17
points per cycle. Spectral purity suffers accordingly; see below.

.. figure:: _static/phase3_spectra.png
   :alt: Time domain, FFT and PSD for one, two and three superimposed tones
   :width: 100%

   One, two and three tones: time domain, FFT magnitude and Welch PSD. Dashed
   lines mark intended frequencies, triangles mark detected peaks.

Every intended tone is recovered to within 0.1 Hz in all three cases. Spectral
purity, though, falls off steeply:

============================  =========  =============
Tones                         SFDR       Noise floor
============================  =========  =============
1 kHz                         58.6 dB    −91.2 dB
1 kHz + 1.5 kHz               50.8 dB    −81.4 dB
1 kHz + 1.5 kHz + 225 Hz      24.0 dB    −64.8 dB
============================  =========  =============

That degradation is the **generator's**, not the capture path's. The wavetable
is 8-bit, so summing and renormalising *N* tones gives each roughly 1/*N* of the
range; the 1.5 kHz component gets only ~17 table points per cycle at a 25 Hz
fundamental; and three tones produce far more intermodulation products than two.
The single-tone noise floor of −91 dB, about 15 bits equivalent, shows the
capture path itself is far cleaner. Anything needing multi-tone fidelity should
be driven from an external source.

.. note::

   Those figures were taken under near-ideal conditions: every tone is a
   multiple of 25 Hz against a 12.5 Hz analysis resolution, so each sat exactly
   on an FFT bin with no spectral leakage. Off-bin tones smear into neighbours
   and measure worse.

How the shapes are verified
---------------------------

Shape is checked **spectrally**, not by comparing samples. A harmonic signature
is invariant to phase, trigger position, gain and offset, none of which a shape
test should depend on — and two of which this driver cannot yet pin down, since
voltage calibration is Phase 4.

Measured against a 1 kHz fundamental, relative to it, in dB:

======================  ======  ======  ======  ======  ======  ======
Shape                   h2      h3      h4      h5      h6      h7
======================  ======  ======  ======  ======  ======  ======
built-in ``SINE``       −39.5   −46.3   −54.1   −59.3   −59.4   −63.4
built-in ``TRIANGLE``   −70.9   −19.0   −91.5   −27.9   −77.0   −33.2
built-in ``SQUARE``     −46.5    −9.5   −46.5   −14.0   −46.5   −16.9
custom triangle table   −68.3   −19.0   −83.4   −28.1   −77.4   −33.7
custom sawtooth table    −6.0    −9.5   −12.0   −14.0   −15.6   −16.9
custom square table     −46.5    −9.5   −46.5   −14.0   −46.6   −16.9
======================  ======  ======  ======  ======  ======  ======

Against the Fourier series — sawtooth has every harmonic at 1/*n*, square has
odd harmonics at 1/*n*, triangle has odd harmonics at 1/*n*\ :sup:`2` — the
agreement is about **0.1 dB** on every entry. The test tolerances were derived
from these measurements rather than guessed.

Two entries carry more weight than the rest. The custom triangle and custom
square reproduce the device's own built-in synthesis to within 0.1 dB, which is
direct evidence that the wavetable write path is *correct* rather than merely
producing something plausible. Both comparisons are asserted in the hardware
test suite.
