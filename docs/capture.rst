Capturing
=========

Phase 3 delivers **raw sample counts**, not volts. Conversion is Phase 4, and the
separation is deliberate: a capture bug and a calibration bug should not be able
to masquerade as one another.

.. code-block:: python

   from bitscope import SerialLink, Transport, VirtualMachine, Waveform
   from bitscope.capture import capture
   from bitscope.generator import start_waveform, stop_waveform

   vm = VirtualMachine(Transport(SerialLink("/dev/cu.usbserial-BSVXIUHK")))
   vm.reset()

   start_waveform(vm, 1000.0, Waveform.SINE, low_v=0.0, high_v=3.3)
   try:
       result = capture(vm, period_s=4e-3, nsamples=1000,
                        trigger_level=0.5, trigger_position=0.25,
                        timeout_s=0.1, awg_running=True)
   finally:
       stop_waveform(vm)

   print(len(result), result.cause.name, result.trigger_index)
   print(result.samples[:8])

Planning is separated from execution. :func:`~bitscope.capture.plan_capture`
resolves a requested window into a capture mode and timebase without touching the
device, so the arithmetic --- where the subtle errors live --- is testable with
no instrument attached.

Verification against the built-in generator
-------------------------------------------

With the generator's output jumpered to channel A, a 1 kHz sine captures like
this:

.. figure:: _static/phase3_loopback.png
   :alt: Intended, measured and difference traces for an AWG loopback capture
   :width: 100%

   Top: the waveform as programmed. Middle: what came back, with the intended
   shape fitted for gain and offset --- necessary because Phase 3 yields counts,
   not volts. Bottom: the difference.

What this establishes, and what it does not:

**Established.** 1000 samples returned in order, triggered rather than timed out,
with the trigger at the requested position. The residual is 0.46 % of the
measured span.

**Characterised.** The residual is *not* noise. Repeat captures correlate at
r = +0.87, and its spectrum peaks at exactly twice the fundamental, so it is
second-harmonic distortion in the analog chain. Wavetable quantisation was the
obvious suspect and is ruled out: 8-bit quantisation would contribute about
17 counts RMS and be broadband, against the 69 counts concentrated at 2f that
were measured. The random component is about 25 counts RMS. Whether the
distortion originates in the generator's output stage, the channel A input path,
or loading between them cannot be separated without an external reference.

.. warning::

   **This does not verify the sample rate.** The generator's output frequency is
   derived from the same primary clock as the sampler, so measuring one against
   the other is self-referential: the observed samples-per-cycle equals the
   programmed ratio however wrong the absolute clock is. The 0.001 % agreement
   above is a consistency check, not a calibration.

   ``primary_clock_rate_hz`` accordingly remains inherited-unverified, and
   :class:`~bitscope.capture.Capture` reports ``sample_rate_is_verified = False``.
   Settling it needs a frequency reference external to the device.
