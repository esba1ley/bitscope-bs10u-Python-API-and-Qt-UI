#!/usr/bin/env python3
r"""Re-anchor the voltage and time scales to a better reference.

Each scale reduces to a **single scalar**, because the model structure is
already fixed:

Voltage
    Every volt this driver reports traces back to one anchor: the shared
    converter scale, referred on 2026-09-20 to an Arduino's nominal 3.3 V
    regulator rail and carrying that rail's ~2 % tolerance. If the anchor's
    true value is ``k`` times what was assumed, then ``converter_scale_v``,
    ``converter_offset_v`` and ``converter_bottom_limit_v`` are all wrong by
    that same factor ``k``. Apply a DC voltage you have measured
    independently and compare the two *in converter volts* --- the channel's
    own correction backed out of **both** sides, so that
    ``k = unapply(applied) / unapply(reported)`` and nothing of the channel
    survives into a constant that is shared (JOURNAL C-32). Because ``k``
    carries nothing of the measuring channel, the per-channel gains and offsets
    survive a re-anchor unchanged and ``voltage`` mode writes none of them:
    a re-anchor common to both channels leaves their A/B ratio alone. A meter
    reading replaces the 2 % with the meter's accuracy and needs no new model.

Per channel
    ``ConverterLo`` and ``ConverterHi`` are single registers: one ADC window
    chopped between the channels. A difference between the channels therefore
    cannot live in the shared scale, and lives in each channel's own gain and
    offset instead (D-0022). ``channel`` mode establishes those two numbers
    against the same reference, and moves nothing shared.

Time
    Every second traces back to the primary clock rate, measured 2026-09-20 to
    ~25 ppm. Apply a frequency you trust, measure it, and correct in the same
    way.

    "A frequency you trust" is the whole difficulty. A stock Arduino crystal
    is not one: the board used for that measurement ran **+635 ppm** fast,
    which would have put the clock 615 ppm wrong --- an order of magnitude
    larger than the error being looked for. Calibrate the source against the
    host first, with ``bench/clock_transfer.py --reference monotonic
    --ntp-server <server>``: neither host clock is trustworthy alone, since
    ``time.monotonic()`` has no NTP correction and ``time.time()`` is stepped
    by NTP mid-run (D-0033, ``docs/clock.rst``).

Usage::

    # Voltage: tie a known DC source to the channel, measure it with a DMM.
    python3 spike/calibrate_absolute.py voltage --applied 2.4971 --channel A

    # Repeat with several voltages for a better estimate:
    python3 spike/calibrate_absolute.py voltage --applied 1.0 2.5 3.0 --channel A

    # One channel's gain, against the same known source. Moves nothing shared,
    # so it neither needs nor invalidates the other channel's numbers.
    python3 spike/calibrate_absolute.py channel --applied 2.4971 --channel A

    # One channel's offset, from a grounded input. --applied means nothing
    # here and is not accepted.
    python3 spike/calibrate_absolute.py channel --zero --channel A

    # Time: feed a known-frequency square wave in.
    python3 spike/calibrate_absolute.py time --applied 10000.0 --channel A

Without ``--write`` nothing is written. Each mode prints the corrected
constants beside the value it replaces, so a second run tells you whether the
last one converged, and says where they would go::

    would write to ~/.config/bitscope/units.yaml for the attached unit

With ``--write [PATH]`` the same constants are recorded in the units file (the
active one, or ``PATH``) for the attached unit's serial, each ``measured`` with
the ``--reference`` and a ``--uncertainty-rel`` converted per constant. Notes
are generated from the run; the entry replaced moves to the constant's
``history``. Only an offset's uncertainty floors on the reading's spread
(``max(rel * |value|, spread)``, since a relative figure on a near-zero value
would claim false exactness; for ``--zero`` the spread usually dominates). Every
other uncertainty is ``--uncertainty-rel`` times the value, the spread going in
the note. Refused when the unit reports no serial, or when two units are
attached and neither is named with ``--serial`` or ``--port``::

    python3 spike/calibrate_absolute.py voltage --applied 2.4971 --channel A \
        --write --reference "Fluke 87V" --uncertainty-rel 0.005
"""

import argparse
import datetime
import sys
from pathlib import Path

import numpy as np

from bitscope import (
    AmbiguousDeviceError,
    Scope,
    UnitsFileError,
    default_units_path,
    write_unit_constants,
)
from bitscope.analysis import estimate_frequency_crossings

SCRIPT = "spike/calibrate_absolute.py"


def measure_dc(scope, channel, applied, settle=5):
    """Return the mean voltage the driver currently reports on a channel.

    **The window matters, and the default one is the wrong place to measure.**
    Leaving it unset selects the widest window, whose bottom sits at
    ``converter_lo_min`` --- inside the knee where the converter saturates and
    the model is a straight-line approximation to a curve. Measured against a
    3.3 V rail, the widest window reads 3.131 V where every window clear of the
    knee agrees on 3.288--3.299 V. Calibrating there would have folded a 5 %
    modelling error into the constant it was trying to establish.

    So the window is chosen around the applied voltage instead, which keeps
    ``ConverterLo`` well above the knee and also spends more of the converter's
    range on the signal.
    """
    window = (min(-0.5, applied - 1.0), applied + 1.0)
    readings = []
    for _ in range(settle):
        trace = scope.capture(
            channels=(channel,),
            duration_s=4e-3,
            samples=1000,
            volts=window,
            timeout_s=0.05,
        )[channel]
        readings.append(trace.mean_v)
    return float(np.mean(readings)), float(np.std(readings))


def measure_frequency(scope, channel, repeats=15):
    """Return the frequency the driver reports on a channel, and its spread.

    Uses :func:`~bitscope.analysis.estimate_frequency_crossings` rather than an
    FFT peak. A parabola through a spectral peak is biased by where the tone
    falls within a bin, by up to a few hundred ppm, and that bias would land
    whole in the constant this script exists to produce. Crossings have no bin
    to be biased by; what is left is scatter, which is why this averages.
    """
    readings = []
    for _ in range(repeats):
        trace = scope.capture(
            channels=(channel,), duration_s=20e-3, samples=4000, timeout_s=0.05
        )[channel]
        estimate = estimate_frequency_crossings(trace.volts, trace.sample_rate_hz)
        if estimate > 0.0:
            readings.append(estimate)
    if not readings:
        return 0.0, 0.0
    return float(np.mean(readings)), float(np.std(readings))


def _measured(value, uncertainty, *, method, reference, date, note):
    """Return the units-file fields of one ``measured`` constant."""
    return {
        "value": value,
        "provenance": "measured",
        "date": date,
        "uncertainty": uncertainty,
        "reference": reference,
        "method": method,
        "note": note,
    }


def _readings(k, spread, applied):
    """Describe the run's readings for a note: the factor, its spread, the inputs."""
    text = f"k = {k:.5f}"
    if spread:
        text += f" +/- {spread:.5f}"
    return text + " over applied " + ", ".join(f"{a:g}" for a in applied)


#: Every constant a voltage re-anchor moves: each is referred to the same anchor.
VOLTAGE_CONSTANTS = (
    "converter_scale_v",
    "converter_offset_v",
    "converter_bottom_limit_v",
    "counts_per_volt",
    "converter_window_v",
)


def _provenance_summary(model, names, what):
    """Describe, from the resolved model, whether ``names`` are already trusted.

    Printed from the provenance actually in force for the attached unit, never
    assumed: a unit with no units-file entry runs on TYPICAL constants, and
    telling its owner they are "already MEASURED" would be false.
    """
    provenance = {name: model.constants[name].provenance.value.upper() for name in names}
    listed = ", ".join(f"{name} {value}" for name, value in provenance.items())
    if all(model.constants[name].trusted for name in names):
        return (
            f"  Already trusted ({listed});\n"
            f"  this re-anchors {what} to a better reference rather than\n"
            "  changing its provenance."
        )
    return (
        f"  Not yet trusted ({listed});\n"
        "  --write records the corrected values as MEASURED against --reference."
    )


def voltage_updates(model, *, channel, k, spread, applied, reference, uncertainty_rel, date):
    """Build the units-file updates for a voltage re-anchor.

    Every anchor-dependent constant moves by ``k`` except ``counts_per_volt``,
    which is a reciprocal and moves by ``1/k``. Uncertainty is relative, so
    each constant's is ``uncertainty_rel * |value|`` (element-wise for the
    window). No channel gain or offset is written: ``k`` is a ratio of
    converter volts with the measuring channel's correction backed out of both
    sides, so it cancels that channel's gain and offset, and every channel's
    existing correction stays valid over the rescaled converter (JOURNAL C-32,
    C-42).
    """
    method = f"{SCRIPT} voltage, channel {channel}"
    note = (
        f"voltage re-anchor on channel {channel} against {reference}; "
        f"{_readings(k, spread, applied)}; relative uncertainty {uncertainty_rel:g}"
    )

    def entry(value, unrounded):
        unc = (
            [uncertainty_rel * abs(v) for v in unrounded]
            if isinstance(value, list)
            else uncertainty_rel * abs(unrounded)
        )
        return _measured(value, unc, method=method, reference=reference, date=date, note=note)

    updates = {
        name: entry(round(model[name] * k, 4), model[name] * k)
        for name in ("converter_scale_v", "converter_offset_v", "converter_bottom_limit_v")
    }
    # A reciprocal: each count worth k times more volts means 1/k as many counts per volt.
    cpv = model["counts_per_volt"] / k
    updates["counts_per_volt"] = entry(round(cpv, 1), cpv)
    low_v, high_v = model["converter_window_v"]
    updates["converter_window_v"] = entry(
        [round(low_v * k, 4), round(high_v * k, 4)], [low_v * k, high_v * k]
    )
    return updates


def time_updates(model, *, k, spread, applied, reference, uncertainty_rel, date):
    """Build the units-file update for the primary clock rate."""
    rate = model["primary_clock_rate_hz"] * k
    return {
        "primary_clock_rate_hz": _measured(
            round(rate),
            uncertainty_rel * rate,
            method=f"{SCRIPT} time",
            reference=reference,
            date=date,
            note=(
                f"primary clock measured against {reference}; "
                f"{_readings(k, spread, applied)}; relative uncertainty {uncertainty_rel:g}"
            ),
        )
    }


def channel_gain_updates(
    *, channel, gain, raw, spread, applied, reference, uncertainty_rel, date
):
    """Build the units-file update for one channel's gain."""
    return {
        f"channel_{channel.lower()}_gain": _measured(
            round(gain, 5),
            uncertainty_rel * abs(gain),
            method=f"{SCRIPT} channel {channel}",
            reference=reference,
            date=date,
            note=(
                f"channel {channel} gain against {reference}: applied {applied:.4f} V, "
                f"raw {raw:.4f} V (+/- {spread:.4f}); relative uncertainty {uncertainty_rel:g}"
            ),
        )
    }


def channel_offset_updates(
    *, channel, offset_v, reported, spread, reference, uncertainty_rel, date
):
    """Build the units-file update for one channel's offset.

    The relative uncertainty of a number near zero is meaningless, so the
    uncertainty is the larger of it and the reading's own spread.
    """
    return {
        f"channel_{channel.lower()}_offset_v": _measured(
            round(offset_v, 4),
            max(uncertainty_rel * abs(offset_v), spread),
            method=f"{SCRIPT} channel {channel} --zero",
            reference=reference,
            date=date,
            note=(
                f"channel {channel} offset from a grounded input ({reference}): "
                f"read {reported:+.4f} V (+/- {spread:.4f}) through the previous offset"
            ),
        )
    }


def open_scope(args):
    """Open the unit the arguments name, or the only one attached."""
    if args.port or args.serial:
        return Scope(args.port, serial=args.serial)
    return Scope.discover()


def record(args, scope, updates):
    """Write ``updates`` for the attached unit; return an exit status."""
    try:
        write_unit_constants(args.units_path, scope.serial, scope.revision, updates)
    except UnitsFileError as err:
        print(f"error: {err}", file=sys.stderr)
        return 1
    print(f"\n  wrote {', '.join(updates)} to {args.units_path}")
    return 0


def main(argv=None):
    """Measure a known reference and report the corrected constants."""
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("mode", choices=("voltage", "time", "channel"))
    ap.add_argument(
        "--applied",
        type=float,
        nargs="+",
        help="the value(s) you measured independently; required except with --zero",
    )
    ap.add_argument("--channel", default="A", choices=("A", "B"))
    ap.add_argument("--port", default=None)
    ap.add_argument(
        "--zero",
        action="store_true",
        help="measure this channel's offset from a grounded input instead of its gain",
    )
    ap.add_argument("--serial", default=None, help="choose the unit by its FTDI serial")
    ap.add_argument(
        "--write",
        nargs="?",
        const="",
        default=None,
        metavar="PATH",
        help="record the result in the units file (default: the active one) for this unit",
    )
    ap.add_argument("--reference", help="what the applied value was taken from; for --write")
    ap.add_argument(
        "--uncertainty-rel",
        type=float,
        help=(
            "relative uncertainty of the reference, e.g. 0.005; for --write "
            "(an offset floors on the reading spread instead when that is larger)"
        ),
    )
    ap.add_argument(
        "--date",
        type=datetime.date.fromisoformat,
        default=None,
        help="date of the measurement, ISO (default: today)",
    )
    args = ap.parse_args(argv)
    if args.port and args.serial:
        ap.error("--port and --serial both choose the unit; give one")
    if args.write is not None:
        if not args.reference:
            ap.error("--write requires --reference")
        if args.uncertainty_rel is None or args.uncertainty_rel < 0:
            ap.error("--write requires --uncertainty-rel, a non-negative fraction")
    args.units_path = Path(args.write) if args.write else default_units_path()
    date = args.date or datetime.date.today()
    if args.zero and args.mode != "channel":
        ap.error("--zero belongs to 'channel' mode; it measures one channel's offset")
    # --zero measures a grounded input, so there is no applied value to name.
    # Requiring one unconditionally made the user invent a number that was then
    # ignored; accepting one silently would be worse still.
    if args.zero and args.applied:
        ap.error("--applied means nothing with --zero: the input is grounded")
    if not args.zero and not args.applied:
        ap.error("--applied is required except with 'channel --zero'")

    try:
        scope_context = open_scope(args)
    except AmbiguousDeviceError as err:
        print(f"error: {err}\nPass --serial or --port to choose a unit.", file=sys.stderr)
        return 1

    with scope_context as scope:
        model = scope.model
        print(f"{scope!r}\n")
        verb = "writing" if args.write is not None else "would write"
        print(f"{verb} to {args.units_path} for {scope.serial or '<no serial>'}\n")
        if args.write is not None and scope.serial is None:
            print(
                "error: this unit reports no serial; cannot key it in a units file",
                file=sys.stderr,
            )
            return 1

        if args.mode == "channel":
            name = args.channel
            if args.zero:
                reported, spread = measure_dc(scope, name, 0.0)
                correction = scope.correction(name)
                # measure_dc reports through the *current* offset, so back it out
                # before computing the new one, or each run oscillates instead of
                # converging -- same reciprocal trap as the gain branch below.
                print(f"\n  grounded {name}: {reported:+.4f} V (+/- {spread:.4f})")
                print("\n--- corrected constants ---\n")
                # The previous value is printed beside the new one because the
                # check on this branch is "run, paste, run again, see it hold
                # still". A formula that oscillates between two wrong values
                # looks exactly like a converged one without it (JOURNAL C-31).
                print(
                    f'  "channel_{name.lower()}_offset_v": '
                    f"{correction.offset_v - reported:.4f}   "
                    f"(was {correction.offset_v:.4f})"
                )
                if args.write is None:
                    return 0
                return record(
                    args,
                    scope,
                    channel_offset_updates(
                        channel=name,
                        offset_v=correction.offset_v - reported,
                        reported=reported,
                        spread=spread,
                        reference=args.reference,
                        uncertainty_rel=args.uncertainty_rel,
                        date=date,
                    ),
                )
            applied = args.applied[0]
            reported, spread = measure_dc(scope, name, applied)
            correction = scope.correction(name)
            # measure_dc reports through the *current* correction, so back it out
            # before computing the new one, or each run compounds the last.
            raw = correction.unapply(reported)
            print(f"\n  applied {applied:.4f} V   raw {raw:.4f} V   (+/- {spread:.4f})")
            print("\n--- corrected constants ---\n")
            gain = (applied - correction.offset_v) / raw
            print(f'  "channel_{name.lower()}_gain": {gain:.5f}   (was {correction.gain:.5f})')
            if args.write is None:
                return 0
            return record(
                args,
                scope,
                channel_gain_updates(
                    channel=name,
                    gain=gain,
                    raw=raw,
                    spread=spread,
                    applied=applied,
                    reference=args.reference,
                    uncertainty_rel=args.uncertainty_rel,
                    date=date,
                ),
            )

        factors = []
        for applied in args.applied:
            if args.mode == "voltage":
                reported, spread = measure_dc(scope, args.channel, applied)
                # k moves the *shared* converter scale, so it has to be a ratio
                # of converter volts --- this channel's correction backed out of
                # **both** sides. Gain and offset then cancel exactly: if the
                # shared scale is wrong by a factor m, unapply(applied) is
                # m * unapply(reported) whatever the channel, which is what a
                # constant being shared has to mean. Backing the correction out
                # of the denominator alone leaves the gain standing, and reports
                # a channel-dependent 0.07--0.19 % correction on an instrument
                # that is already right (JOURNAL C-32).
                correction = scope.correction(args.channel)
                measured = correction.unapply(reported)
                applied_raw = correction.unapply(applied)
                line = (
                    f"  applied {applied:9.4f} V   reported {reported:9.4f} V   "
                    f"raw {measured:9.4f} V (+/- {spread:.4f})"
                )
                factor_format = ".5f"
            else:
                reported, spread = measure_frequency(scope, args.channel)
                measured = reported
                applied_raw = applied
                line = (
                    f"  applied {applied:9.3f} Hz  reported {reported:9.3f} Hz "
                    f"(+/- {spread:.3f})"
                )
                factor_format = ".6f"
            # Guard the reading as the device gave it, never the corrected one:
            # a dead input reads 0.0000 V, and backing channel A's offset out of
            # that gives +0.0049 V --- which sails past a test for zero and
            # prints a meaningless k as if it were a measurement. The `measured`
            # half of the test only keeps the division below safe (JOURNAL C-32).
            if abs(reported) < 1e-6 or measured == 0:
                print(line)
                print("    reported zero; check the connection")
                return 1
            print(f"{line}  k = {applied_raw / measured:{factor_format}}")
            factors.append(applied_raw / measured)
            if len(args.applied) > 1:
                input("    change the source to the next value, then press Enter... ")

        k = float(np.mean(factors))
        spread = float(np.std(factors)) if len(factors) > 1 else 0.0
        print(
            f"\n  correction factor k = {k:.5f}"
            + (f" +/- {spread:.5f} over {len(factors)} points" if spread else "")
        )
        if abs(k - 1) < 0.002:
            print("  (within 0.2% of unity: the assumed value was already close)")

    print("\n--- corrected constants ---\n")
    if args.mode == "voltage":
        # Every voltage constant is referred to the same anchor, so every one
        # of them moves. Listing only the three the converter model reads would
        # leave the other two stale and disagreeing with it.
        for name in ("converter_scale_v", "converter_offset_v", "converter_bottom_limit_v"):
            print(f'  "{name}": {model[name] * k:.4f}   (was {model[name]:.4f})')
        # counts_per_volt is a reciprocal: if each count is worth k times more
        # volts, a volt is worth 1/k times as many counts. It scales the other
        # way, and multiplying it here would double the error rather than fix it.
        print(
            f'  "counts_per_volt": {model["counts_per_volt"] / k:.1f}   '
            f"(was {model['counts_per_volt']:.1f}, note the reciprocal)"
        )
        low_v, high_v = model["converter_window_v"]
        print(
            f'  "converter_window_v": ({low_v * k:.4f}, {high_v * k:.4f})   '
            f"(was ({low_v:.2f}, {high_v:.2f}))"
        )
        print()
        print(_provenance_summary(model, VOLTAGE_CONSTANTS, "the scale"))
        print("  Note the reference and its uncertainty in each constant's note,")
        print("  or the next reader will assume the old one.")
        print("\n  The channel_*_gain and channel_*_offset_v constants survive this")
        print("  unchanged and are not written: k is a ratio of converter volts")
        print("  with the channel's own correction backed out of both sides, so it")
        print("  carries nothing of either channel, and a re-anchor common to both")
        print("  leaves their A/B ratio alone. Re-establish them ('channel")
        print("  --channel A', then B) only if they were obtained some other way.")
        for name in ("A", "B"):
            gain = model.constants.get(f"channel_{name.lower()}_gain")
            if gain is not None and not gain.trusted:
                print(
                    f"\n  channel_{name.lower()}_gain is {gain.provenance.value.upper()},"
                    " not this unit's own. After this write, establish it against the"
                    " same source:"
                )
                print(f"      channel --applied <volts> --channel {name} --write ...")
    else:
        rate = model["primary_clock_rate_hz"]
        clock = model.constants["primary_clock_rate_hz"]
        print(
            f'  "primary_clock_rate_hz": {rate * k:,.0f}   '
            f"(was {rate:,.0f}, provenance {clock.provenance.value.upper()})"
        )
        print()
        print(_provenance_summary(model, ("primary_clock_rate_hz",), "the clock"))
    if args.write is None:
        return 0
    common = {
        "k": k,
        "spread": spread,
        "applied": args.applied,
        "reference": args.reference,
        "uncertainty_rel": args.uncertainty_rel,
        "date": date,
    }
    if args.mode == "voltage":
        updates = voltage_updates(model, channel=args.channel, **common)
    else:
        updates = time_updates(model, **common)
    return record(args, scope, updates)


if __name__ == "__main__":
    sys.exit(main())
