Using the instrument
====================

:class:`~bitscope.scope.Scope` is the layer you should normally use. Everything
beneath it speaks in registers, counts and device modes; this one speaks in
**volts and seconds**.

.. code-block:: python

   from bitscope import Scope

   with Scope.discover() as scope:
       trace = scope.capture(duration_s=4e-3, volts=(-1, 4.5))["A"]
       print(trace.volts[:10], trace.seconds[:10])

That is the whole thing: discover, capture, read. The context manager closes the
link and stops the generator if one is running, so no pin is left driven.

Choosing a unit
---------------

:meth:`Scope.discover() <bitscope.scope.Scope.discover>` opens *the* attached
BitScope. With two attached it refuses to guess, raising
:class:`~bitscope.scope.AmbiguousDeviceError` with each device node and its USB
serial: the units differ in their calibration, and which one enumerates first
is an accident. Say which one you mean:

.. code-block:: python

   scope = Scope(serial="<serial>")                    # by FTDI serial
   scope = Scope("/dev/cu.usbserial-<serial>")         # or by device node

   scope.serial        # the unit's FTDI serial, or None if the link reports none
   scope.unit_label    # its units-file label, else the serial, else "unidentified"
   scope               # <Scope BS001003 · <serial> (unit 1) on /dev/cu...>

Giving both a port and a serial is a :class:`ValueError`. The serial is also
what selects the unit's calibration: each unit's measured constants live in a
units file under its serial, and a unit with no entry reads as uncalibrated.
See :ref:`the units file <units-file>`.

A trace
-------

:class:`~bitscope.scope.Trace` carries both the converted and the raw data,
along with enough metadata to know what you are looking at.

.. code-block:: python

   trace.volts            # numpy array, calibrated
   trace.seconds          # numpy array, zero at the trigger point
   trace.counts           # the raw device counts behind the volts
   trace.sample_rate_hz
   trace.peak_to_peak_v, trace.mean_v, trace.rms_v
   trace.triggered        # stopped on a trigger, not a timeout
   trace.clipped()        # signal reached the edges of the window

The time axis is zeroed at the trigger, so pre-trigger samples are negative --
the convention a bench oscilloscope uses. A capture that times out has no
trigger point, and its axis starts at zero instead.

At the fastest rates, a capture that times out is sampled more slowly than
asked: the instrument never leaves the rate it uses while waiting for the
trigger. ``trace.sample_rate_hz`` and ``trace.seconds`` report the rate the
samples really had, so trust them rather than the rate you requested.

How fast can it capture?
------------------------

About **18 captures per second** on one channel, and **11.5** on two --- the
dump sequence repeats per channel.

Capture time is almost entirely per-exchange latency, not data volume: 250
samples costs 52 ms and 4000 costs 60 ms. **Ask for generous records**; there is
no speed argument for small ones.

The floor is the FTDI bridge's 16 ms latency timer, paid on every exchange
with the instrument. It is not adjustable through ``pyserial``.

Choosing a window
-----------------

``volts=(low, high)`` selects the input window. Narrowing it improves resolution
proportionally, from 183 µV/count across −4 … +8 V down to 23 µV/count across
+1 … +2.5 V. Omitting it selects the widest available window, which cannot clip
but resolves most coarsely --- and is the one window whose readings should not
be trusted to better than a few percent: its bottom lies in the converter's
saturation knee, where the straight-line conversion is fitting a curve. Measured
against one 3.3 V rail, every window clear of the knee agrees within 0.3 % and
the widest reads 0.16 V low. Prefer an explicit window for anything you intend
to read a number off; the GUI opens on ``-1 … +4.5 V`` for this reason.

.. code-block:: python

   scope.widest_window_v            # what the device can span
   scope.capture(volts=(0, 3.3))    # narrow, fine resolution
   scope.capture()                  # widest: cannot clip, least accurate

Requesting a window below the converter's floor is not an error; the bottom
simply pins, widening the window. Requesting one above its ceiling raises
:class:`~bitscope.calibrate.CalibrationError` and tells you the limit.

Both channels
-------------

.. code-block:: python

   traces = scope.capture(channels=("A", "B"), duration_s=1e-3, trigger="A")
   a, b = traces["A"], traces["B"]

The two channels share one capture buffer, so each gets half the samples and
half the rate.

Generating a signal
-------------------

.. code-block:: python

   scope.generate(1000.0)                       # 1 kHz sine, 0-3.3 V
   scope.generate(1000.0, sawtooth_table())     # a custom wavetable
   scope.stop_generator()

See :doc:`generator` for shapes, limits and measured behaviour.

.. warning::

   **Both axes are referred to a reference outside the instrument, which is not
   the same as being accurate.**

   Both flags are **per unit**, and report ``True`` only for a unit whose
   entry in the units file says so. For unit 1, ``trace.volts_are_absolute``
   reports ``True``: its converter scale is anchored to an external regulated
   rail, whose own ~2 % tolerance every reported voltage inherits.
   ``trace.seconds_are_absolute`` reports ``True``: its primary clock was
   measured to about ± 25 ppm against a reference transferred from the host's
   NTP-disciplined clock. A unit with no entry --- including unit 1, if the
   units file is not selected --- reports ``False`` for both.

   The flags are **per trace**, not per device. Each channel carries its own
   gain, so a channel whose gain has not been established reports ``False`` on
   its own trace while the other reports ``True``;
   :attr:`~bitscope.scope.Scope.volts_are_absolute` is the conservative
   device-level answer over both. See :doc:`calibration`.

Capturing logic
---------------

The eight logic inputs, L0 to L7, are captured together:

.. code-block:: python

   trace = scope.capture_logic(duration_s=4e-3, samples=4000, trigger="L0")
   trace.pin("L0")        # numpy array of 0 and 1
   trace.samples          # one byte per sample; bit k is Lk
   trace.seconds          # zero at the triggering edge
   trace.triggered        # False if it timed out, or was free-running

**Triggering.** ``trigger="L3"`` waits for a rising edge on L3, or a falling
one with ``trigger_falling=True``. A pattern waits for a combination of
levels to *become* true; pins it does not name are ignored:

.. code-block:: python

   scope.capture_logic(trigger={"L0": 1, "L2": 0})

``trigger=None`` free-runs, which on this instrument means capturing when the
timeout expires: a trigger that compares nothing never fires. Free-running
above 10 MSa/s therefore runs at 10 MSa/s.

**Two kinds of hold-off**, for patterns that repeat inside a burst:

- ``trigger_idle_s`` is applied by the instrument within one capture: the
  pattern must have been absent at least this long before it counts, so the
  trigger locks onto the first edge after a quiet gap. From 4 samples up to
  131,070 samples at the chosen rate --- 131 ms at 1 MSa/s, 3.3 ms at
  40 MSa/s --- in steps of two samples. With a finite ``timeout_s`` the
  idle also counts against the timeout's own range, so at slow rates a long
  idle may need ``timeout_s=None``.
- ``holdoff_s`` on :meth:`~bitscope.scope.Scope.capture_logic_repeatedly` is a
  bench oscilloscope's hold-off: no trigger within ``holdoff_s`` of the
  previous one. It is kept on the host, between captures, and timed from
  when the instrument reports the capture complete, which can be up to
  about 16 ms late: the hold-off can run that much long, never short.
  Anything under the ~50 ms a re-arm takes is met anyway.

.. code-block:: python

   for trace in scope.capture_logic_repeatedly(holdoff_s=0.5, count=10, trigger="L0"):
       ...

Logic rates run from 2441 Sa/s to 40 MSa/s. Above 10 MSa/s the instrument
samples the stretch before the trigger at 10 MSa/s and the rest at the rate
asked for; ``trace.seconds`` accounts for it, and for frequency analysis use
``trace.uniform_span()``, which returns only the evenly sampled part.

Going lower
-----------

:attr:`~bitscope.scope.Scope.vm` exposes the underlying
:class:`~bitscope.vm.VirtualMachine` for register-level work, and
``Scope(vm=...)`` accepts one you built yourself — useful for testing against a
fake transport, or for configuring the link differently.
