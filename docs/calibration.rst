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

   with Scope.discover() as scope:      # or Scope(serial=...) with two units attached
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

   **Anchored is not accurate.** Unit 1's ``scale`` and ``offset`` were referred
   on 2026-09-20 to an external regulated rail --- an Arduino's nominal 3.3 V
   regulator output --- replacing the generator amplitude previously assumed,
   which was circular, the generator being the thing measured.
   :attr:`~bitscope.calibrate.ConverterCalibration.is_absolute` reports
   ``True`` when the converter's scale, offset and bottom limit are all trusted
   (D-0032), and it means only that they are referred to something outside the
   instrument.

   **That rail was good to ~2 %:** a nominal LDO output is not a calibrated
   source. On 2026-12-21 a multimeter reading at the channel pin replaced it,
   finding the rail 0.64 % off; see below.

What is and is not established
------------------------------

**Settled, without needing a voltage reference.** The structure: one affine map,
applied independently to each end, no discrete ranges, cross-coupling below
0.2 %. The two registers agree on slope to within 1.1 % and on offset to within
0.3 %. This conclusion was invariant to the generator's assumed amplitude,
because both ends inherited that assumption equally and it cancelled.

**Settled to about ± 0.5 %.** The absolute values, **18.3916 V per unit and
−7.5695 V**, were referred on 2026-12-21 to a multimeter (± 0.5 %) reading the
source at the channel pin, on a header with nothing else connected. They are
unit 1's: its entry in the units file carries them with their provenance and
the meter's tolerance (see `Per-unit calibration: the units file`_). The
earlier anchor, an Arduino's 3.3 V rail, had been **0.64 %** off, inside its
~2 % tolerance.

Each channel's gain and offset were measured against the same reading in the
same session, so neither channel is the reference for the other.

What a single-point calibration cannot remove is about **10--15 mV that
depends on the capture window**. The model maps both window registers with one
shared scale, though their slopes differ by about 1 %, and each correction
moves the window it selects. Checked against the meter across four windows,
the two channels read between −4 and +14 mV off at 3.284 V.

Upstream's BS05 figures, 18.333 and −7.517, sit 0.3 % and 0.7 % away.

**Calibrate with nothing else on the header.** Measured with the logic and
UART benches still attached, the scale came out 0.45 % different.

.. _units-file:

Per-unit calibration: the units file
------------------------------------

Two BS10Us report the same revision, ``BS001003``, and nothing in the ``?``
reply tells them apart. Their constants nonetheless differ: each runs from its
own crystal, rated only to 100 ppm, and each analog front end has its own gain
and zero. A constant measured on one unit says nothing about the next, so the
ones that vary by unit --- the names in
:data:`~bitscope.models.UNIT_CONSTANTS`: the primary clock rate, the converter
scale, offset, knee and window, and each channel's gain, offset and zero ---
are kept out of the package, in a YAML **units file keyed by the unit's FTDI
serial**. The serial is the ``<serial>`` in ``/dev/cu.usbserial-<serial>``,
and the only identity the device exposes.

Which file is read
   ``$BITSCOPE_UNITS`` if set, and then the file must exist. Otherwise
   ``$XDG_CONFIG_HOME/bitscope/units.yaml``, falling back to
   ``~/.config/bitscope/units.yaml``; a missing default file is not an error
   and simply holds no units. :func:`~bitscope.units.default_units_path` gives
   the answer for the current environment.

When it is read
   Once, when the instrument is opened: :meth:`VirtualMachine.model()
   <bitscope.vm.VirtualMachine.model>` resolves the revision, the link's serial
   and the file together, and caches the result for every later capture. An
   edit made while the instrument is open is not seen until it is reopened:
   after editing the units file, close the :class:`~bitscope.scope.Scope` and
   open a new one. (``vm.model(refresh=True)`` re-reads the file but does not
   reach an open ``Scope``, which keeps the calibration and corrections it built
   when it opened.) A link that reports no serial never consults the file.

How it applies
   :func:`~bitscope.units.resolve_model` lays the unit's entry over the model's
   constants, **one constant at a time**. A constant the entry does not set
   keeps the model's value.

The file names the unit, the revision it must report, and each constant with
its evidence. Unit 1, the bench owner's, is kept in the repository as
``bench/units.yaml``:

.. code-block:: yaml

   schema: bitscope-units/1
   units:
     BSVXIUHK:
       revision: BS001003
       label: unit 1
       constants:
         primary_clock_rate_hz:
           value: 40002700
           provenance: measured
           date: 2026-09-20
           uncertainty: 1000
           reference: "OSEPP Uno Timer1 10 kHz, transferred from host time.time() over 300 s"
           method: "spike/calibrate_absolute.py time"
           note: free text, carrying the reasoning

A constant's ``provenance`` is one of ``measured``, ``derived``,
``provisional`` or ``unknown``; ``typical``, ``documented`` and ``inherited``
describe the model or another unit and are refused. A ``measured`` constant
needs a ``method``, any constant naming a ``reference`` needs an
``uncertainty``, and an ``unknown`` one has ``value: null``. A constant
replaced by the calibration script keeps its predecessors under ``history``,
newest first.

**A file that is wrong fails loudly.** Malformed YAML, an unknown field, a
revision that differs from what the device reports, or a missing required
field raises :class:`~bitscope.errors.UnitsFileError` when the instrument is
opened, naming the file, the serial, the key and, for a syntax error, the line.
Ignoring a bad file is exactly how a calibrated unit would come to report
itself uncalibrated with nobody noticing --- or an unverified number come to be
trusted.

What "uncalibrated" means
~~~~~~~~~~~~~~~~~~~~~~~~~

A unit with no entry is fully usable. Its unit-level constants are
:attr:`~bitscope.models.Provenance.TYPICAL`: the clock at the vendor's nominal
40 MHz, everything else at unit 1's values. Its volts are therefore good to
about 0.5 % plus whatever separates it from unit 1, and its seconds to the
crystal's 100 ppm rating. ``TYPICAL`` is not trusted, so
``volts_are_absolute`` and ``seconds_are_absolute`` both report ``False``,
and the GUI shows an *uncalibrated unit: typical constants* badge.

A partial entry is honoured constant by constant. A unit with a measured clock
and nothing else reports ``seconds_are_absolute = True`` and
``volts_are_absolute = False``, which is the truth. A channel's volts are
absolute only when the converter (its scale, offset and bottom limit), that
channel's gain **and** its offset are all trusted, so "absolute" vouches for
zero as well as for scale.

.. note::

   **Without the units file, your own calibrated unit reads uncalibrated.**
   That is correct rather than a fault: the driver cannot know a unit it has no
   entry for. Point ``BITSCOPE_UNITS`` at the file, or put it at the default
   path:

   .. code-block:: sh

      export BITSCOPE_UNITS=bench/units.yaml     # relative: run from the repository root
      pytest -q -m hardware --expect-absolute yes

   A relative ``BITSCOPE_UNITS`` resolves against the current directory, so run
   from the repository root or give an absolute path. The hardware tier always
   checks every absolute flag --- the converter's, the clock's, and each
   channel's volts --- against what the selected file's entry for the unit
   says. ``--expect-absolute yes|no`` additionally requires every one of them
   to read as given, so a run against the wrong file fails instead of agreeing
   with it.

Writing the file
~~~~~~~~~~~~~~~~

Edit it by hand if you like --- comments are kept --- but the calibration
script writes it for you. Every mode of ``spike/calibrate_absolute.py`` takes
``--write [PATH]`` (the active file by default), with ``--reference`` naming
what the applied value came from and ``--uncertainty-rel`` its relative
uncertainty. The script records each result as ``measured`` under the attached
unit's serial, generates the note from the run, and moves the entry it
replaces into ``history``. An offset's uncertainty is the larger of the
relative figure and the reading's own spread, since a relative uncertainty on
a value near zero would claim an exactness the measurement does not have.

Without ``--write`` nothing is written: the script prints the new value beside
the one it would replace, and where it would write. Run it twice; the second
run shows whether the first converged.

The write goes through :func:`~bitscope.units.write_unit_constants`, which
validates the whole result before replacing the file atomically, so a reader
sees the old file or the new one and never a partial one. There is **no
lock**: do not run two writers against one file at once.

.. note::

   **Re-anchoring the voltage scale leaves both channels' gains alone.**
   ``voltage`` mode on channel X rescales only the five shared converter
   constants and writes no channel gain or offset. Its factor ``k`` is a ratio
   of converter volts with channel X's own correction backed out of both the
   applied and the reported value, so X's gain and offset cancel out of it; the
   rescale is common to both channels, and each channel's existing correction
   stays valid over it. Re-establish the gains with ``channel`` mode only if
   they were obtained some other way.

Bringing up a new unit
----------------------

What to do when a further BS10U is plugged in, in order. First select the
units file for the whole session, so that every step below reads and writes
the same one (a relative path resolves against the current directory: run
from the repository root, or give an absolute path):

.. code-block:: sh

   export BITSCOPE_UNITS=<units file>

Each step that writes is a ``--write`` run of ``spike/calibrate_absolute.py``;
with more than one unit attached, name the new one with ``--serial`` on every
command.

1. **Find its serial.** ``python -m serial.tools.list_ports -v`` lists it,
   with the USB descriptor strings; record the output and the ``?`` reply, and
   photograph the board. With two units attached and none chosen,
   :class:`~bitscope.scope.Scope` raises
   :class:`~bitscope.scope.AmbiguousDeviceError`, which lists both.

2. **Snapshot its registers at power-on**, before anything is written to it,
   and compare against unit 1's:

   .. code-block:: sh

      python3 spike/snapshot_registers.py --serial <serial> -o unit2_power_on.txt
      diff tests/fixtures/power_on_registers.txt unit2_power_on.txt

   The power-on converter values and the PLL settings are assumed to be the
   same on every unit and stay in the model. Any that differ belong to the
   unit instead, which is a code change, not a units-file entry.

3. **Add a stub entry** --- the serial, ``revision`` and a ``label``, with no
   constants --- and confirm the unit still reads uncalibrated: the GUI
   (``bitscope-scope --serial <serial>``) shows the badge, and
   ``pytest -q -m hardware --serial <serial> --expect-absolute no`` passes.

4. **Measure each channel's zero**, input tied to its ground pin:

   .. code-block:: sh

      python3 spike/calibrate_absolute.py channel --zero --channel A --serial <serial> \
          --write --reference "input tied to ground" --uncertainty-rel 0
      python3 spike/calibrate_absolute.py channel --zero --channel B --serial <serial> \
          --write --reference "input tied to ground" --uncertainty-rel 0

5. **Anchor the voltage scale on channel B** against a known DC source --- a
   meter reading, or failing that a regulator rail and its tolerance. Measure
   it **at the channel pin**, after any series resistor, and with **nothing
   else connected to the header**:

   .. code-block:: sh

      python3 spike/calibrate_absolute.py voltage --applied <volts> --channel B \
          --serial <serial> --write --reference "<source>" --uncertainty-rel <fraction>

6. **Each channel's gain against the new anchor:** the same source on channel
   B, then moved to channel A (substitution). This must come after step 5,
   which it depends on. The anchor writes no channel gain, so a new unit's
   gains are still ``typical`` until this step; on channel B it confirms a
   gain of about 1.0 and records it as this unit's own.

   .. code-block:: sh

      python3 spike/calibrate_absolute.py channel --applied <volts> --channel B \
          --serial <serial> --write --reference "<source>" --uncertainty-rel <fraction>
      python3 spike/calibrate_absolute.py channel --applied <volts> --channel A \
          --serial <serial> --write --reference "<source>" --uncertainty-rel <fraction>

7. **Measure the clock** against a frequency reference that has itself been
   transferred from the host's NTP-disciplined clock. A stock crystal is not
   good enough: the board used for unit 1 ran 635 ppm fast, ten times the
   effect being measured. The fixture, the transfer, and how the result is
   checked are in :doc:`clock`.

   .. code-block:: sh

      python3 spike/calibrate_absolute.py time --applied <hz> --channel A \
          --serial <serial> --write --reference "<source>" --uncertainty-rel <fraction>

8. **Run the hardware tier against it**, expecting every absolute flag ---
   converter, clock, and each channel's volts --- to read ``True``, and look at
   the status bar: the badge should be gone.

   .. code-block:: sh

      pytest -q -m hardware --serial <serial> --expect-absolute yes
