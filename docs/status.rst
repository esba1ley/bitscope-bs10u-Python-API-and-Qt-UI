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
     - **Partial.** The converter model is settled; the absolute scale is not.
   * - 5
     - Instrument API, v1.0
     - **Partial.** :class:`~bitscope.scope.Scope` is done and the 3.11/3.12/3.13
       matrix is green. ``v1.0.0`` is **not tagged** (D-0013).
   * - 6
     - Beyond v1.0
     - Unscheduled: logic capture, protocol decode, GPI/GPO, ``STREAM`` mode.
   * - 7
     - Real-time GUI
     - **In progress.** PySide6 + pyqtgraph (D-0014). A usable oscilloscope
       runs against the instrument --- both channels, timebase, window,
       trigger, generator and measurements --- with optional spectrum,
       waterfall and X/Y displays. The persistence display follows. See
       :doc:`gui`.

The suite runs in tiers: protocol tests needing no instrument, and
hardware-in-the-loop tests against a real BS10U, with the protocol tier green
across Python 3.11, 3.12 and 3.13. ``pytest -q`` reports the current count ---
it is deliberately not quoted here, because a number written into prose is
stale by the next commit.

Why v1.0 is not tagged
----------------------

One axis remains **self-consistent but not traceable**, and the driver says so
rather than letting a caller assume otherwise:

- ``Trace.volts_are_absolute`` is ``False`` --- the converter scale rests on a
  generator amplitude assumed to be exactly 3.3 V.

``Trace.seconds_are_absolute`` is now ``True``. The primary clock rate was
measured on this unit on 2026-09-20 against an NTP-traceable reference, which
confirmed the inherited 40 MHz to within 67 ppm.

Ratios and shapes are trustworthy on both axes, and time is now trustworthy in
absolute terms as well. Absolute voltages are not. That closes with a single
reading from a known DC source, and ``spike/calibrate_absolute.py`` reduces it
to one command. Tagging a 1.0 whose voltage axis is uncalibrated would
overstate the release.

Settled
-------

Questions that were open and are now answered:

**The primary clock rate.** Measured at **40.0027 MHz +/- 0.0010 MHz** on
2026-09-20, confirming rather than overturning the 40 MHz inherited from a
BS05: the difference is +67 ppm against a combined uncertainty of about
25 ppm. The built-in generator cannot settle this, since it runs from the same
clock and the measurement is therefore self-referential. An Arduino's
crystal-derived 10 kHz square wave served as the reference, itself first
calibrated against the host's NTP-disciplined clock --- necessary, not
fastidious, because the stock board ran **635 ppm fast**, ten times the effect
being looked for. See :doc:`calibration`.

**How the analog range is implemented.** There are no discrete ranges.
``ConverterLo`` and ``ConverterHi`` each select one end of a continuous window
through the *same* affine map --- slopes agreeing within 1.1 %, offsets within
0.3 %, cross-coupling below 0.2 %. bitlib's four "ranges" are host-side presets.
See :doc:`calibration`.

**Why dual-channel capture transposed its channels.** The first capture with
both channels enabled, following a single-channel one, landed on the wrong
interleave phase in about a quarter of attempts --- returning each channel's
samples under the other's name. No reset settles the phase (``!``, ``K``, ``U``
and rewriting the dump registers all left the rate unchanged at 8--11 in 30);
taking a capture does. :func:`~bitscope.capture.capture` now discards one
capture on entry to dual-channel mode, which costs about 105 ms on the
transition only. Measured 0 in 30 after the fix, against 9 in 30 before.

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

Still open
----------

.. todo::

   **The absolute voltage scale.** ``converter_scale_v`` and
   ``converter_offset_v`` are referred to an assumed 3.3 V generator amplitude
   and are marked ``PROVISIONAL``. Upstream's BS05 figures differ by about 1 %,
   which is *inside* that uncertainty --- so the data is consistent with the two
   sharing an analog scale and cannot establish a difference either way.

.. todo::

   **What the device EEPROM holds.** Deliberately not probed (D-0012): the
   ``w`` opcode writes non-volatile memory irreversibly and no specification for
   it survives. Not on the critical path, since calibration is by
   self-measurement regardless.

.. todo::

   **GPI / GPO and the 3.3 V rail.** No obvious representation in ``bitlib.h``;
   may hang off ``LogicControl`` or the ``Map0..Map7`` pin-select registers.

.. todo::

   **``STREAM`` mode throughput in Python.** Unmeasured. Does not affect
   triggered capture, so it cannot block v1.0.
