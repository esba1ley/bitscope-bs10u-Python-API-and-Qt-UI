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

Two things stand between counts and volts, and
:meth:`~bitscope.scope.Scope.capture` does both for you. Call it rather than
converting by hand:

.. code-block:: python

   from bitscope import Scope

   with Scope.discover() as scope:
       trace = scope.capture(channels=("A",), volts=(-1.0, 4.5))["A"]
       trace.volts        # input volts, already corrected for this channel

If you are working below that level --- driving
:func:`~bitscope.capture.capture` directly, say --- both steps are yours to
make:

.. code-block:: python

   from bitscope import calibration_for, corrections_for
   from bitscope.capture import capture

   model = vm.model()
   cal = calibration_for(model)
   lo, hi = cal.settings_for(-1.0, 4.5)        # pick a window in volts

   result = capture(vm, converter_lo=lo, converter_hi=hi, ...)["A"]
   converter_volts = cal.counts_to_volts(
       result.samples, lo, hi, full_scale=result.full_scale
   )
   volts = corrections_for(model)["A"].apply(converter_volts)

Neither argument is optional in practice:

``full_scale`` must come from the capture.
   The fast modes return **one byte per sample**, so it is 255 rather than
   65535 from 2 MSa/s upward. Letting it default made every capture above
   1 MSa/s come back compressed 256× toward the window bottom, looking flat.

The channel's correction is the second half of the model.
   ``ConverterLo`` and ``ConverterHi`` are single registers --- one ADC window
   chopped between the channels --- so a channel's own gain and offset cannot
   live in the shared calibration and live in
   :class:`~bitscope.calibrate.ChannelCorrection` instead. Skipping it leaves
   that channel's front end uncorrected.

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

   **Anchored is not accurate.** ``scale`` and ``offset`` were referred on
   2026-09-20 to an external regulated rail --- an Arduino's nominal 3.3 V
   regulator output --- replacing the generator amplitude previously assumed,
   which was circular, the generator being the thing measured.
   :attr:`~bitscope.calibrate.ConverterCalibration.is_absolute` reports
   ``True``, and it means only that the scale is referred to something outside
   the instrument.

   **The uncertainty is ~2 %, and it is entirely the reference's:** a nominal
   LDO output is not a calibrated source. One reading from a trusted meter
   replaces that 2 % with the meter's accuracy and needs no new model --- only
   a different scale factor.

What is and is not established
------------------------------

**Settled, without needing a voltage reference.** The structure: one affine map,
applied independently to each end, no discrete ranges, cross-coupling below
0.2 %. The two registers agree on slope to within 1.1 % and on offset to within
0.3 %. This conclusion was invariant to the generator's assumed amplitude,
because both ends inherited that assumption equally and it cancelled.

**Settled to ~2 %.** The absolute values, **18.5108 V per unit and −7.6186 V**,
referred to the external rail on 2026-09-20; the device model carries them with
their provenance and the reference's tolerance. Re-anchoring moved the scale by
only **+0.11 %**, so the previously assumed amplitude was already well inside
the rail's own tolerance --- the measurement anchored the scale rather than
sharpening it. Upstream's BS05 figures, 18.333 and −7.517, sit 0.9 % and 1.2 %
away, still comfortably inside 2 %, so the data remains *consistent* with the
BS10 sharing the BS05's analog scale and cannot establish a difference either
way.

**To sharpen it:** one reading from a trusted meter. The model's structure is
fixed and the anchoring method is unchanged; only the number moves.
