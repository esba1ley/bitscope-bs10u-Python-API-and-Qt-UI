Measuring the primary clock
===========================

Every second this driver reports comes from one number per unit: the
``primary_clock_rate_hz`` in its units-file entry. This page describes how that number
is measured against a reference outside the instrument. It then works through
the measurement taken on 2026-11-21, which validated unit 1's stored clock and,
with it, the reference-clock fixture before that fixture is used on a second
unit.

Why the instrument cannot measure itself
----------------------------------------

The built-in waveform generator runs from the same crystal as the sampler.
Capturing the generator therefore returns the programmed number of samples per
cycle however wrong the crystal is; it checks consistency, not time (see
:doc:`capture`). An outside reference is unavoidable, and a stock Arduino
crystal is not one by itself: the boards used here run 600--650 ppm fast, more
than twenty times the uncertainty being claimed.

The reference chain
-------------------

Each link is measured; none is assumed.

1. **NTP**, queried with ``sntp`` (read-only; it sets nothing) before and after
   the run.
2. **The host's clocks.** ``time.monotonic()`` is never adjusted, so its rate
   is steady but uncorrected. ``time.time()`` is disciplined by NTP, so it is
   corrected but can be slewed or stepped at any moment. The NTP queries
   measure the rate of both over the run.
3. **The Uno's crystal.** An Uno toggles D9 at a nominal 10 kHz from Timer1
   hardware --- no software touches the edge --- and prints ``MARK <n>`` every
   10 000 D9 cycles. ``bench/clock_transfer.py`` timestamps each mark on both
   host clocks and fits D9's true frequency.
4. **The BitScope.** D9 also drives channel A through 1 kohm.
   ``bench/measure_reference.py`` estimates its frequency in every capture
   on the unit's *stored* clock, over the same minutes.

If the BitScope reads D9 as ``f_measured`` while its true frequency is
``f_reference``, the unit's clock is::

    clock_true = clock_stored * f_reference / f_measured

Fixture, wiring and commands: ``bench/README.md``.

The fit
-------

Mark ``k`` arrives at host time ``t_k``. With a constant mark period ``T``::

    t_k = t_0 + k * T + e_k

``T`` and ``t_0`` are fitted by ordinary least squares. The residuals ``e_k``
are the USB arrival jitter, plus any change in the host clock's rate during
the run. D9 is ``10 000 / T``. The standard error of the slope is::

    sigma_T = sqrt( sum(e_k^2) / (n - 2) / sum((k - mean(k))^2) )

D9's relative error equals the slope's. That standard error describes the
scatter only; a bias in the host clock passes through it untouched, which is
what the NTP bracket is for.

**The NTP bracket.** At each end of the run, five queries give the true time
as ``time.time() + offset``. Over the baseline between the two ends, a host
clock's rate error is its elapsed time over the true elapsed time, minus one.
A frequency fitted on a clock running ``eps`` fast is corrected as
``f * (1 + eps)``. Each end's error is its queries' mean stated error over
``sqrt(5)``, and the two ends add in quadrature.

The 2026-11-21 run on unit 1
----------------------------

Thirty minutes, from 21:27:55 Pacific, with the transfer and the BitScope log
started together. Evidence: ``bench/evidence/*_2026-11-21T212755.json``.
Figures: ``bench/plot_clock_validation.py``.

.. figure:: _static/clock_transfer.png
   :width: 100%

   **Top:** 1800 marks against a nominal 1 s period. The downward slope is
   the Uno running 649 ppm fast. **Middle:** the residuals.
   ``time.monotonic()`` stays within about +/-2 ms throughout. ``time.time()``
   jumps by about 12 ms near 6.5 minutes and changes slope: NTP adjusted the
   wall clock during the measurement. Both clocks show a sawtooth roughly a
   minute long. The Uno's USB bridge appears to release serial data in fixed
   ~4 ms batches [unconfirmed], so arrival times are rounded to that period
   and the rounding slides through it; it averages out of the fit.
   **Bottom:** the NTP offsets either side of the run. Over 1811 s,
   ``time.monotonic()`` ran 4.32 ppm slow and ``time.time()`` 3.67 ppm fast,
   each +/- 2.43 ppm.

.. figure:: _static/clock_bitscope.png
   :width: 100%

   Unit 1's 21 405 readings of D9 on its stored clock. The first 11 captures,
   taken while the Uno restarted after its port was opened, read flat and are
   excluded. Individual readings fall in two clusters, near +28 and -20 ppm.
   At this capture rate D9 lasts almost exactly 20 samples, so its edges keep
   the same position on the sample grid for many cycles at a time, and the
   crossing estimate inherits a quantisation error that depends on where the
   edges sit. The one-minute means scatter by about +/-2 ppm; the Uno drifted
   -2.5 ppm over the run, and that drift is common to both halves of the
   measurement.

.. figure:: _static/clock_result.png
   :width: 100%

   The implied clock by each reference, against the stored 40 002 700 Hz and
   its +/- 25 ppm.

.. list-table:: Results
   :header-rows: 1

   * - Reference for D9
     - D9 true (Hz)
     - Implied clock (Hz)
     - Against stored
   * - ``time.monotonic()``, NTP-corrected (adopted)
     - 10 006.4517
     - **40 002 647**
     - **-1.3 ppm**
   * - ``time.monotonic()`` alone
     - 10 006.4950
     - 40 002 820
     - +3.0 ppm
   * - ``time.time()``
     - 10 006.4221
     - 40 002 529
     - -4.3 ppm

The BitScope's mean reading was 10 006.4649 Hz. All three references put
unit 1's clock within 5 ppm of the stored value. The stored value stands, and
the fixture is validated for use on another unit.

Uncertainty
-----------

.. list-table::
   :header-rows: 1

   * - Source
     - ppm
     - How established
   * - Crossing-estimator bias
     - <= 15
     - Bounded on 2026-09-20 and not re-tested here. The two-cluster readings
       above show that this term is real.
   * - NTP bracket
     - 2.4
     - The queries' stated errors (about 6.5 ms each). The scatter between
       queries suggests 0.2 ppm. A constant asymmetry in the network path
       cancels and is not covered.
   * - Uno drift, not cancelled
     - ~0.5
     - -2.5 ppm across the run, logged over the same minutes on both sides
   * - BitScope mean
     - 0.26
     - Scatter of one-minute block means. The per-capture standard error,
       0.14 ppm, understates it because successive captures are correlated.
   * - Transfer fit
     - 0.06
     - Slope standard error, 1800 marks
   * - **Combined (root sum of squares)**
     - **~15**
     -

The estimator dominates. Tightening the claim means capturing at a rate whose
sample period does not divide D9's period, or over longer records, and then
re-bounding the estimator; the reference chain is already good to a few ppm.

The first attempt
-----------------

An earlier ten-minute run the same evening, referenced to ``time.time()``,
implied a clock 55 ppm low --- outside the stored uncertainty. In that run the
two host clocks disagreed by 58 ppm, and ``time.time()``'s residuals were ten
times ``time.monotonic()``'s. The transfer script did not yet record raw marks,
so the cause could not be shown directly. The run above shows the same
mechanism directly: NTP adjusting the wall clock during a measurement. That is
why the reference is now ``time.monotonic()`` with its rate measured by an NTP
bracket. The first run's evidence is kept in ``bench/evidence/``.
