Converting counts to volts
==========================

The analog front end has **no discrete ranges**. ``ConverterLo`` and
``ConverterHi`` each select one end of a continuous input window, and both pass
through the *same* affine map::

    bottom_v = scale * ConverterLo + offset
    top_v    = scale * ConverterHi + offset
    volts    = bottom_v + (count / 65535) * (top_v - bottom_v)

.. figure:: _static/phase4_converter_window.png
   :alt: Converter register values against the window edges they select
   :width: 100%

   Left: both registers lie on one line, so they are not different mechanisms.
   Right: any window inside the range can be selected, trading span against
   resolution.

This settles a question the two surviving reference implementations answered
incompatibly. ``bitlib`` exposes four discrete ranges on ``POD``; ``scopething``
exposes none and programs the converter window directly. The device agrees with
``scopething``: bitlib's four "ranges" must be host-side presets over these two
registers. Phase 2 had already found no range-select register anywhere in the
map, and this confirms it directly.

Usage
-----

.. code-block:: python

   from bitscope import identify, calibration_for
   from bitscope.capture import capture

   cal = calibration_for(vm.model())
   lo, hi = cal.settings_for(-1.0, 4.5)        # pick a window in volts

   result = capture(vm, converter_lo=lo, converter_hi=hi, ...)["A"]
   volts = cal.counts_to_volts(result.samples, lo, hi)

Narrowing the window improves resolution proportionally --- from 183 µV/count
across −4 .. +8 V down to 23 µV/count across +1 .. +2.5 V.

Limits
------

The window bottom **saturates near −5.22 V**. It is fully pinned below a
``ConverterLo`` of about 0.08 and approaches the floor through a smooth knee up
to roughly 0.15. :class:`~bitscope.calibrate.ConverterCalibration` clamps at
0.1292, where the fitted line meets the floor, which keeps the worst-case model
error near 0.08 V at the knee and under 0.03 V elsewhere. Requesting a window
below the floor is not an error --- the bottom simply pins, widening the window.

At the top, a ``ConverterHi`` of 0.95 works cleanly, where upstream clamps a
BS05 at 0.88.

.. warning::

   **The absolute scale is not calibrated.** ``scale`` and ``offset`` were
   measured against a generator amplitude *assumed* to be exactly 3.3 V, which
   is itself uncalibrated. Every voltage this module produces is therefore
   self-consistent but not traceable.

   :attr:`~bitscope.calibrate.ConverterCalibration.is_absolute` reports
   ``False``, and the underlying constants are marked
   :attr:`~bitscope.models.Provenance.PROVISIONAL` so that
   :meth:`~bitscope.models.DeviceModel.require` refuses them.

What is and is not established
------------------------------

**Settled, without needing a voltage reference.** The structure: one affine map,
applied independently to each end, no discrete ranges, cross-coupling below
0.2 %. The two registers agree on slope to within 1.1 % and on offset to within
0.3 %. This conclusion is invariant to the generator's true amplitude, because
both ends inherit that assumption equally and it cancels.

**Not settled.** The absolute values, 18.490 V per unit and −7.610 V. Upstream's
BS05 figures are 18.333 and −7.517, differing by 0.9 % and 1.2 % — comfortably
inside the uncertainty from the assumed generator amplitude. The data is
therefore *consistent* with the BS10 sharing the BS05's analog scale, and cannot
establish a difference either way.

**To close it:** one known DC source. The model's structure is already fixed, so
a single traceable measurement converts every provisional constant here into a
measured one.
