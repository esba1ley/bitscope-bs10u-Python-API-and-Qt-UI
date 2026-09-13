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


def measure_dc(scope, channel, settle=3):
    """Return the mean voltage the driver currently reports on a channel."""
    readings = []
    for _ in range(settle):
        trace = scope.capture(
            channels=(channel,),
            duration_s=4e-3,
            samples=1000,
            timeout_s=0.05,
        )[channel]
        readings.append(trace.mean_v)
    return float(np.mean(readings)), float(np.std(readings))


def measure_frequency(scope, channel):
    """Return the frequency the driver currently reports on a channel."""
    trace = scope.capture(channels=(channel,), duration_s=20e-3, samples=4000, timeout_s=0.05)[
        channel
    ]
    y = trace.volts - trace.volts.mean()
    spectrum = np.abs(np.fft.rfft(y * np.hanning(len(y))))
    peak = int(np.argmax(spectrum[1:]) + 1)
    # Parabolic interpolation of the peak for sub-bin resolution.
    if 1 <= peak < len(spectrum) - 1:
        a, b, c = spectrum[peak - 1 : peak + 2]
        peak = peak + 0.5 * (a - c) / (a - 2 * b + c)
    return float(peak * trace.sample_rate_hz / len(y))


def main(argv=None):
    """Measure a known reference and report the corrected constants."""
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("mode", choices=("voltage", "time"))
    ap.add_argument(
        "--applied",
        type=float,
        nargs="+",
        required=True,
        help="the value(s) you measured independently",
    )
    ap.add_argument("--channel", default="A", choices=("A", "B"))
    ap.add_argument("--port", default=None)
    args = ap.parse_args(argv)

    with Scope(args.port) if args.port else Scope.discover() as scope:
        model = scope.model
        print(f"{scope!r}\n")
        factors = []
        for applied in args.applied:
            if args.mode == "voltage":
                reported, spread = measure_dc(scope, args.channel)
                print(
                    f"  applied {applied:9.4f} V   reported {reported:9.4f} V "
                    f"(+/- {spread:.4f})   k = {applied / reported:.5f}"
                )
            else:
                reported = measure_frequency(scope, args.channel)
                spread = 0.0
                print(
                    f"  applied {applied:9.2f} Hz  reported {reported:9.2f} Hz  "
                    f"k = {applied / reported:.5f}"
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
        for name in ("converter_scale_v", "converter_offset_v", "converter_bottom_limit_v"):
            print(
                f'  "{name}": {model[name] * k:.4f}   '
                f"(was {model[name]:.4f}, provenance MEASURED)"
            )
        print("\n  Provenance.PROVISIONAL -> measured on all three, and")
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
