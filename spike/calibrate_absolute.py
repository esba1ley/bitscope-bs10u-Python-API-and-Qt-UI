#!/usr/bin/env python3
"""Turn the provisional voltage and time scales into traceable ones.

Both outstanding calibrations reduce to a **single scalar** each, because the
model structure is already fixed:

Voltage
    Every volt this driver reports traces back to a generator amplitude assumed
    to be exactly 3.3 V. If the true amplitude is ``k * 3.3`` then
    ``converter_scale_v``, ``converter_offset_v`` and
    ``converter_bottom_limit_v`` are all wrong by the same factor ``k``. Apply a
    DC voltage you have measured independently, see what the driver reports, and
    ``k = applied / reported``.

Time
    Every second traces back to an inherited 40 MHz primary clock. Apply a
    frequency you trust, measure it, and correct in the same way.

    "A frequency you trust" is the whole difficulty. A stock Arduino crystal
    is not one: the board used for this measurement ran **+615 ppm** fast,
    which is an order of magnitude larger than the error being looked for.
    Calibrate the source against the host's NTP-disciplined clock first ---
    note that on macOS that means ``time.time()``, since ``time.monotonic()``
    is ``mach_absolute_time()`` and carries no NTP correction at all.

Usage::

    # Voltage: tie a known DC source to the channel, measure it with a DMM.
    python3 spike/calibrate_absolute.py voltage --applied 2.4971 --channel A

    # Repeat with several voltages for a better estimate:
    python3 spike/calibrate_absolute.py voltage --applied 1.0 2.5 3.0 --channel A

    # Time: feed a known-frequency square wave in.
    python3 spike/calibrate_absolute.py time --applied 10000.0 --channel A

Neither mode writes anything. Each prints the corrected constants for you to
paste into ``bitscope/models.py``, together with the provenance change.
"""

import argparse
import sys

import numpy as np

from bitscope import Scope
from bitscope.analysis import estimate_frequency_crossings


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


def main(argv=None):
    """Measure a known reference and report the corrected constants."""
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("mode", choices=("voltage", "time", "channel"))
    ap.add_argument(
        "--applied",
        type=float,
        nargs="+",
        required=True,
        help="the value(s) you measured independently",
    )
    ap.add_argument("--channel", default="A", choices=("A", "B"))
    ap.add_argument("--port", default=None)
    ap.add_argument(
        "--zero",
        action="store_true",
        help="measure this channel's offset from a grounded input instead of its gain",
    )
    args = ap.parse_args(argv)

    with Scope(args.port) if args.port else Scope.discover() as scope:
        model = scope.model
        print(f"{scope!r}\n")

        if args.mode == "channel":
            name = args.channel
            if args.zero:
                reported, spread = measure_dc(scope, name, 0.0)
                correction = scope.correction(name)
                # measure_dc reports through the *current* offset, so back it out
                # before computing the new one, or each run oscillates instead of
                # converging -- same reciprocal trap as the gain branch below.
                print(f"\n  grounded {name}: {reported:+.4f} V (+/- {spread:.4f})")
                print("\n--- paste into bitscope/models.py ---\n")
                print(
                    f'  "channel_{name.lower()}_offset_v": {correction.offset_v - reported:.4f}'
                )
                return 0
            applied = args.applied[0]
            reported, spread = measure_dc(scope, name, applied)
            correction = scope.correction(name)
            # measure_dc reports through the *current* correction, so back it out
            # before computing the new one, or each run compounds the last.
            raw = correction.unapply(reported)
            print(f"\n  applied {applied:.4f} V   raw {raw:.4f} V   (+/- {spread:.4f})")
            print("\n--- paste into bitscope/models.py ---\n")
            print(
                f'  "channel_{name.lower()}_gain": {(applied - correction.offset_v) / raw:.5f}'
            )
            return 0

        factors = []
        for applied in args.applied:
            if args.mode == "voltage":
                reported, spread = measure_dc(scope, args.channel, applied)
                print(
                    f"  applied {applied:9.4f} V   reported {reported:9.4f} V "
                    f"(+/- {spread:.4f})   k = {applied / reported:.5f}"
                )
            else:
                reported, spread = measure_frequency(scope, args.channel)
                print(
                    f"  applied {applied:9.3f} Hz  reported {reported:9.3f} Hz "
                    f"(+/- {spread:.3f})  k = {applied / reported:.6f}"
                )
            if reported == 0:
                print("    reported zero; check the connection")
                return 1
            factors.append(applied / reported)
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

    print("\n--- paste into bitscope/models.py ---\n")
    if args.mode == "voltage":
        # Every PROVISIONAL voltage constant inherits the same assumed scale,
        # so every one of them moves. Listing only the three the converter
        # model reads would leave the other two stale and disagreeing with it.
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
        print("\n  Provenance.PROVISIONAL -> measured on all five, and")
        print("  ConverterCalibration.is_absolute then reports True.")
    else:
        rate = model["primary_clock_rate_hz"]
        print(
            f'  "primary_clock_rate_hz": {rate * k:,.0f}   '
            f"(was {rate:,.0f}, provenance MEASURED)"
        )
        print("\n  Provenance.INHERITED -> measured, and")
        print("  Capture.sample_rate_is_verified then reports True.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
