Project status
==============

Phases are ordered by risk retirement rather than by architectural layer. Full
detail, including per-phase exit criteria and what was deliberately left unmet,
is in ``.claude/PLAN.md``.

.. list-table::
   :widths: 6 34 60
   :header-rows: 1

   * - Phase
     - Work
     - State
   * - 0
     - Bench contact
     - **Complete.** Revision ``BS001003``; echo discipline and ``\r`` reply
       framing confirmed on hardware.
   * - 1
     - Transport and virtual machine
     - **Complete.** Opcode encoder, register map, echo-verified transport.
   * - 2
     - Identification and per-model constants
     - **Complete.** Model table with provenance on every constant. EEPROM
       deliberately not probed (D-0012).
   * - 3
     - Triggered analog capture
     - **Complete** on both channels. The sample-rate criterion was
       unachievable as written --- it needed a reference external to the
       device, which the built-in generator cannot be. Settled on the bench
       2026-09-20.
   * - 4
     - Calibration to volts
     - **Complete.** The converter model is settled, and the absolute scale is
       referred to a multimeter: about ± 0.5 %, plus up to ~15 mV depending on
       the capture window. Both channels' gains and offsets are measured.
   * - 5
     - Instrument API, v1.0
     - **Complete.** :class:`~bitscope.scope.Scope` is done and the 3.11/3.12/3.13
       matrix is green. **Complete:** ``v1.0.0`` released 2026-12-21.
   * - 6
     - Beyond v1.0
     - Unscheduled: the generator as a feature, ``STREAM`` mode, a live
       sigrok driver. Logic capture and GPI/GPO are now Phases 9 and 10.
   * - 7
     - Real-time GUI
     - **In progress.** PySide6 + pyqtgraph (D-0014). A usable oscilloscope
       runs against the instrument --- both channels, timebase, window,
       trigger, generator and measurements --- with optional spectrum,
       waterfall and X/Y displays, and a persistence trail and measurement
       cursors on each display that draws a curve. Ships in v1.0.0 as a
       **preview**; packaging and documentation are what remain. See :doc:`gui`.
   * - 8
     - Per-unit calibration
     - **Complete.** Constants are keyed by each unit's USB serial in a units
       file, so a second BS10U no longer inherits the first one's calibration;
       an unrecognised unit works but reports both axes uncalibrated, and two
       attached units must be told apart by ``serial=``. Unit 1's constants
       moved unchanged into ``bench/units.yaml``, and the hardware tier passes
       on unit 1 both with the file and without it. The rebuilt
       clock-reference fixture reproduced unit 1's clock within 1.3 ppm (see
       :doc:`clock`). See :ref:`units-file`.
   * - 9
     - Logic capture, UART decode and VCD export
     - **Complete.** The first bench session answered what the vendor's
       documentation left open: how a logic sample is packed, how the logic
       trigger is encoded, and each logic mode's real sample rate. Logic
       capture now works against the instrument, with pattern triggers and
       two kinds of hold-off, and serial (UART) lines decode to bytes with
       timestamps --- proven against an Arduino sending known bytes at 9600
       to 115200 baud. Captures export as VCD files that PulseView and
       sigrok-cli decode. Both analog channels and all eight logic inputs
       can be captured together, on one time axis, triggered on either
       (see :doc:`using`). With an analog trigger, L6 and L7 are not
       captured; their trigger bits are the comparators.
   * - 10
     - GPI/GPO and pin-map investigation
     - **Planned.** Find what drives the GPI and GPO pins, and which internal
       signals the pin map can bring out.
   * - 11
     - Two-unit shared-trigger capture
     - **Planned.** Two units triggered by one shared edge, each on its own
       measured clock. There is no shared sample clock on this hardware.

The suite runs in tiers: protocol tests needing no instrument, and
hardware-in-the-loop tests against a real BS10U, with the protocol tier green
across Python 3.11, 3.12 and 3.13. ``pytest -q`` reports the current count ---
it is deliberately not quoted here, because a number written into prose is
stale by the next commit.

What v1.0's calibration means
-----------------------------

For the bench unit, both axes are now referred to references outside the
instrument, and both flags report ``True`` --- with its units-file entry
selected; calibration is per unit (:ref:`units-file`), and a unit without an
entry reports ``False`` for both:

- ``Trace.seconds_are_absolute`` --- the primary clock rate was measured on this
  unit on 2026-09-20 against an NTP-traceable reference, confirming the
  inherited 40 MHz to within **67 ppm**, with a combined uncertainty of about
  25 ppm.
- ``Trace.volts_are_absolute`` --- the converter scale is referred to a
  multimeter reading at the channel pin (2026-12-21), with each channel's own
  gain and offset measured against it. Accuracy is about **± 0.5 %**, the
  meter's, plus up to ~15 mV that depends on the capture window.

**Read these flags as "anchored outside the instrument", never as "accurate".**
Each constant's note carries its own uncertainty.

With volts at about ± 0.5 %, the bench owner judged the instrument ready, and
``v1.0.0`` was released on 2026-12-21. It contains everything finished and
bench-verified by then:

- analog capture;
- logic capture, UART decoding, VCD export and mixed capture;
- the GUI as an optional preview.

Settled
-------

Questions that were open and are now answered:

**The absolute voltage scale.** Referred on 2026-09-20 to an external 3.3 V
regulator rail rather than to the waveform generator's own assumed amplitude,
which was circular --- the generator being the thing measured. Re-anchored on
2026-12-21 to a multimeter reading at the channel pin: the rail had been
**0.64 %** off, inside its ~2 % tolerance. Accuracy is now about **± 0.5 %**,
the meter's, plus up to ~15 mV that depends on the capture window, because one
shared scale maps both window registers whose slopes differ by about 1 %. Both
channels' gains and offsets are measured against the same reading. Calibrate
with nothing else on the header: other circuitry shifted the result by 0.45 %.

Two candidate references on the same board disagreed by 2.09 %, and the
disagreement settled which to trust: the converter is linear to 1.1 %, so three
known points must be collinear, and ground plus the regulated rail plus a
nominal 5 V logic high are not. The logic high is the odd one out --- its true
level is 4.905 V, which is what an AVR output sitting at USB-derived V_CC
actually is. See :doc:`calibration`.

**The primary clock rate.** Measured at **40.0027 MHz +/- 0.0010 MHz** on
2026-09-20, confirming rather than overturning the 40 MHz inherited from a
BS05: the difference is +67 ppm against a combined uncertainty of about
25 ppm. The built-in generator cannot settle this, since it runs from the same
clock and the measurement is therefore self-referential. An Arduino's
crystal-derived 10 kHz square wave served as the reference, itself first
calibrated against the host's NTP-disciplined clock --- necessary, not
fastidious, because the stock board ran **635 ppm fast**, ten times the effect
being looked for. Re-measured on 2026-11-21 with the rebuilt fixture and an NTP
bracket around the run: **-1.3 ppm** from the stored value, which stands. See
:doc:`clock`.

**How the analog range is implemented.** There are no discrete ranges.
``ConverterLo`` and ``ConverterHi`` each select one end of a continuous window
through the *same* affine map --- slopes agreeing within 1.1 %, offsets within
0.3 %, cross-coupling below 0.2 %. bitlib's four "ranges" are host-side presets.
See :doc:`calibration`.

**Why dual-channel capture transposed its channels.** The first capture with
both channels enabled, following a single-channel one, landed on the wrong
interleave phase in about a quarter of attempts --- returning each channel's
samples under the other's name. No reset settles the phase (``!``, ``K``, ``U``
and rewriting the dump registers all left the rate unchanged at 8--11 in 30).
Re-measured on 2026-12-20: it happens in the slow 16-bit MacroChop mode and in
the two-channel mixed modes, never in AnalogChop or AnalogFastChop. How often
depends on what was captured before, from never to every time. What settles it
is *reading data back*, not capturing. :func:`~bitscope.capture.capture` now
runs a short free-running capture and reads back two samples on entry to
two-channel mode: about 52 ms, and no swap in 410 measured entries. It cannot
consume the caller's trigger, which the earlier warm-up --- a repeat of the
caller's own capture --- did with one-shot signals.

**Does a USB power cycle restore register defaults?** Yes. ``!`` does not ---
it resynchronises the command interpreter only --- but a power cycle restores
every register. Demonstrated with eight sentinel values across the address
space, none of which survived.

**Do the BS10's registers match the BS05's?** At the transport and addressing
layers, confirmed identical. Forty-one capture-path registers are full-width
read/write at exactly the declared addresses and widths. What remains
unverified is semantic: whether each register *means* the same thing.

**Where does the register map come from?** It was inherited from
``jonathanhogg/scopething`` as data, with attribution, and was marked
provisional because it had never been checked against anything the vendor said.
BitScope's own Virtual Machine documentation is now archived in
``reference/bitscope-vm-docs/``, and a comparison against it finds **zero
address mismatches and zero width mismatches** across the 70 registers the two
have in common. Two of ours carry ``scopething``'s names for the vendor's
registers; two more (the EEPROM address and data registers) are not in the
vendor's table and stay marked unconfirmed. The check runs as part of the test
suite, so the archive and the driver cannot drift apart. The archive is
**CC BY-NC-ND 4.0**, not MIT --- see ``THIRD_PARTY_NOTICES.md``.

**Can analog and logic be captured together?** Yes, in six mixed modes, all
measured on the bench before the driver offered them. Both analog channels
and all eight logic inputs share one time axis. The device delivers the analog
record three logic samples late, and the driver corrects for it. A capture can
trigger on either analog channel or on L0 to L5. L6 and L7 cannot trigger it:
in mixed modes their trigger bits are the analog comparators. With an analog
trigger they are not captured either, because those bits then hold the
comparator outputs. See :doc:`using`.

Still open
----------

.. todo::

   **What the device EEPROM holds.** Deliberately not probed (D-0012): the
   ``w`` opcode writes non-volatile memory irreversibly and no specification for
   it survives. Not on the critical path, since calibration is by
   self-measurement regardless.

.. todo::

   **GPI / GPO and the 3.3 V rail.** No obvious representation in ``bitlib.h``.
   The vendor's register table lists a serial port (POD Tx and Rx registers),
   so the working hypothesis is that GPO and GPI are its transmit and receive
   lines. Phase 10 tests it.

.. todo::

   **``STREAM`` mode throughput in Python.** Unmeasured. Does not affect
   triggered capture, so it cannot block v1.0.
