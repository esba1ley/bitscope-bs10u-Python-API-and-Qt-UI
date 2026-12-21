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
   reports ``True``: its converter scale is referred to a multimeter, whose
   ± 0.5 % every reported voltage inherits, plus up to ~15 mV that depends on
   the capture window.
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

.. figure:: _static/logic_timing.png
   :alt: Eight logic lanes against time. L0 carries a 50 kilohertz square
         wave, L1, L4 and L6 are high, the rest low. A red line marks the
         trigger at t equals zero; the record before it is shaded and marked
         10 megasamples per second, after it 40. A zoom below shows each
         sample of L0 around the trigger, spaced 100 nanoseconds until the
         rate switch and 25 after.
   :width: 100%

   A LogicShot capture at 40 MSa/s on the logic and UART benches
   (:doc:`bench`). Before the trigger the instrument samples at 10 MSa/s,
   and ``trace.seconds`` accounts for it. The zoom shows where the rate
   changes: four samples after the triggering edge, not at it.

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

.. figure:: _static/logic_idle.png
   :alt: Two captures of a 5 kilohertz square wave on L0. With a 50
         microsecond idle qualifier the capture triggers on a rising edge
         after a low stretch; with 150 microseconds no edge qualifies and the
         capture times out.
   :width: 100%

   ``trigger_idle_s`` on a square wave low for about 100 µs each period: 50 µs
   of required idle locks onto a rising edge, 150 µs never comes, and the
   capture ends on its timeout.

Logic rates run from 2441 Sa/s to 40 MSa/s. Above 10 MSa/s the instrument
samples the stretch before the trigger at 10 MSa/s and the rest at the rate
asked for; ``trace.seconds`` accounts for it, and for frequency analysis use
``trace.uniform_span()``, which returns only the evenly sampled part.

Decoding serial (UART)
----------------------

:func:`~bitscope.uart.decode_uart` turns a logic capture of a serial line into
bytes with timestamps. Capture so the record starts in the quiet before a
burst: trigger on the line falling, after it has been idle for two frames.

.. code-block:: python

   from bitscope import decode_uart, frames_to_bytes

   baud = 115200
   trace = scope.capture_logic(
       trigger="L4", trigger_falling=True,
       trigger_idle_s=2 * 10 / baud,       # two 8N1 frames of quiet first
       trigger_position=0.02,
       duration_s=12000 / (10 * baud),     # ten samples per bit, ~100 bytes
       samples=12000,
       timeout_s=0.25,
   )
   frames = decode_uart(trace, "L4", baud)            # 8N1 by default
   frames_to_bytes(frames)                            # b"Hello\r\n..."
   frames[0].start_s, frames[0].framing_error         # time, and checks

.. figure:: _static/uart_decode.png
   :alt: An Arduino Uno's serial line on L4 carrying the bytes A to E at
         115200 baud, each frame shaded and labelled with its character, hex
         value and start time; below, the first frame's ten bit cells with a
         red dot at the centre of each, where it is read.
   :width: 100%

   An Uno sending ``ABCDE`` at 115200 baud on the UART bench
   (:doc:`bench`), decoded. Each bit is read at its centre, data bits least
   significant first.

Pass ``parity="even"`` or ``"odd"``, ``stop_bits=2`` and ``data_bits`` (5 to
8) for other framings. Each frame carries its value, its start and end time
on ``trace.seconds``, its start sample, and parity and framing flags; a
framing error with value 0 is a break.

**Timeout.** The instrument's timeout counter has to cover both the wait for
the burst and the record after the trigger, about 0.41 s in all. At 9600
baud the record is 125 ms, which is why the recipe waits 0.25 s. Below
9600 baud, wait at most ``0.4 - 12000 / (10 * baud)`` seconds; below about
3000 baud the record alone outlasts the counter, so take fewer samples or
pass ``timeout_s=None`` and make sure the burst comes.

**Tolerance.** Every frame re-locks on its own start bit, and each bit is
read at its centre. At ten samples per bit a transmitter may run up to 5.25%
slow or 4.0% fast; at four samples per bit, the fewest accepted, 2.5% fast.
An Arduino Uno at a nominal 115200 actually runs about 2.1% fast.

**What it will not return.** A glitch shorter than half a bit, and a frame
cut off by either end of the record. The first byte is trusted only after a
frame's worth of idle line, so a record that starts inside a run of
back-to-back bytes loses that run up to its first gap; the recipe above never
starts there. The same holds after a framing error: a low stop bit can hide
the next byte's start, so the rest of that run is dropped rather than
decoded wrongly.

Not supported: continuous streams (the instrument re-arms between captures,
losing at least 50 ms), automatic baud detection, idle-low lines, 9 data
bits, mark and space parity. Other protocols go through VCD export to
PulseView rather than a native decoder (D-0028).

Capturing analog and logic together
-----------------------------------

:meth:`~bitscope.scope.Scope.capture_mixed` captures one or both analog
channels and all eight logic inputs at once, on one time axis:

.. code-block:: python

   mixed = scope.capture_mixed(
       channels=("A", "B"),
       duration_s=2.25e-3,
       samples=6000,              # logic samples; CHA and CHB get 3000 each
       trigger="B", trigger_falling=True, trigger_level_v=2.5,
   )
   mixed.analog["A"].volts        # a Trace, as Scope.capture returns
   mixed.logic.pin("L4")          # a LogicTrace, as Scope.capture_logic returns
   decode_uart(mixed.logic, "L4", 115200)

Each part is the type its own capture returns, so the meters, spectra, the
UART decoder and VCD export work on it unchanged. The figure shows one: a
generator square on CHA and L0, and an Uno's UART line on both CHB and L4,
triggered on CHB.

.. figure:: _static/mixed_capture.png
   :alt: CHA, CHB and three logic lanes against one time axis, triggered on
         CHB's falling edge; below, a zoom where CHB's samples and L4 fall
         together at t = 0.
   :width: 100%

**Triggers.**

- ``"A"`` or ``"B"`` triggers on an analog edge through ``trigger_level_v``.
- A pin or pattern triggers on logic, exactly as for
  :meth:`~bitscope.scope.Scope.capture_logic`,
  but only on **L0 to L5**: in mixed modes the L6 and L7 trigger bits are the
  analog comparators.
- ``trigger=None`` free-runs. Unlike
  :meth:`~bitscope.scope.Scope.capture`, there is no default trigger
  channel.

**With an analog trigger, L6 and L7 are not captured.** The device records
the comparators' outputs in their bits instead. ``mixed.logic.pin("L6")``
then raises an error saying so, and VCD export leaves them out. A logic
trigger, or free-running, captures all eight.

**Rates and size.**

- The logic inputs are sampled at the device rate, up to 20 MSa/s.
- Each analog channel gets that rate divided by the number of analog
  channels.
- A capture holds at most 6144 logic samples, and the same number of
  analog samples shared between the channels.
- The fast "shot" modes sample before the trigger at 5 MSa/s, as the analog
  ones do.

**Alignment.** The device delivers the analog record three logic samples
behind the logic record. The driver corrects for it, so the same edge seen
on an analog channel and a logic input lands at the same time, to within
about one sample.

Exporting to VCD
----------------

Any protocol beyond UART is decoded by sigrok's tools, PulseView and
``sigrok-cli``, run as separate programs on an exported file. That keeps
their GPL code out of this package (D-0028):

.. code-block:: python

   from bitscope import write_vcd

   write_vcd(trace, "burst.vcd", names={"L4": "uno_tx"})   # all eight pins
   write_vcd(trace, "spi.vcd", pins=["L0", "L1", "L2"],
             names={"L0": "sck", "L1": "mosi", "L2": "cs"})

The file is a standard Value Change Dump. Times are integers in a unit
chosen as the largest standard one no larger than half the shortest sample
period: 10 ns at 40 MSa/s, 100 ns at 1 MSa/s. Every sample is kept to within
half a unit, and two samples never share a timestamp. Times start at 0 at
the first sample; the trigger's time, the sample rates and how the capture
ended are in the header comment. Rate changes in fast captures need no
special handling, because VCD stores times rather than sample numbers.

sigrok names each channel after the file's scope, so ``uno_tx`` arrives as
**``bitscope.uno_tx``**. ``sigrok-cli`` decodes UART from an exported file,
checked on 2026-12-19 with sigrok-cli 0.8.0-git against a real Uno burst; the
bytes match :func:`~bitscope.uart.decode_uart`'s::

   sigrok-cli -I vcd -i burst.vcd -P uart:rx=bitscope.uno_tx:baudrate=115200 -A uart=rx-data

sigrok may suggest downsampling, because the file's time unit is finer than
the signal changes. That is harmless: the decode is exact without it.

PulseView decodes the same file (checked 2026-12-19, built from source). Start
it **without scanning for devices**, then import the file:

.. code-block:: sh

   pulseview -D -c -I vcd -i burst.vcd

``-D`` skips PulseView's device scan at startup; ``-c`` stops it restoring a
previous session. From inside PulseView, the **Open** button's drop-down
offers **Import Value Change Dump data**. Add the **UART** decoder, set
**RX** to ``bitscope.uno_tx`` and the baud rate, and the decoded bytes
appear on the decoder's row.

.. warning::

   **Start PulseView with -D while a BitScope is plugged in.** PulseView
   scans for devices at startup unless told not to. After its first run
   with a BitScope attached, the unit was found sending ``0xFF``
   continuously, deaf to the driver's reset, and only a USB power cycle
   recovered it (2026-12-19). The scan is the likely cause, but it was not
   reproduced.

Going lower
-----------

:attr:`~bitscope.scope.Scope.vm` exposes the underlying
:class:`~bitscope.vm.VirtualMachine` for register-level work, and
``Scope(vm=...)`` accepts one you built yourself — useful for testing against a
fake transport, or for configuring the link differently.
