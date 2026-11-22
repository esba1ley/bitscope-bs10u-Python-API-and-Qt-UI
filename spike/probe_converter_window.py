#!/usr/bin/env python3
"""Map ConverterLo/ConverterHi onto the input window they select.

Requires the generator jumpered to an analog input.

The generator's 0 V and 3.3 V rails give two reference points inside whatever
window is selected. Measuring where they land in counts, for many
``(ConverterLo, ConverterHi)`` settings, determines how those registers move the
window. Absolute volts still depend on the generator's true amplitude, which is
uncalibrated --- but the *shape* of the mapping does not, so the range-model
question is answerable without a DC reference.

Clipping is detected and excluded: if the signal reaches the ends of the count
range the min/max no longer mark 0 V and 3.3 V.
"""

import argparse
import itertools
import sys

import numpy as np
from _port import add_port_arguments, resolve_port

from bitscope import SerialLink, Transport, VirtualMachine, Waveform
from bitscope.capture import ConfigurationError, capture
from bitscope.generator import start_waveform, stop_waveform

AWG_LOW_V, AWG_HIGH_V = 0.0, 3.3
FULL_SCALE = 65535


def measure(vm, channel, lo, hi):
    """Capture the generator through one converter setting.

    Returns
    -------
    dict or None
        Measurement, or ``None`` if the capture clipped or was flat.
    """
    params = {
        "channels": (channel,),
        "period_s": 4e-3,
        "nsamples": 1000,
        "trigger_level": 0.5,
        "awg_running": True,
        "converter_lo": lo,
        "converter_hi": hi,
    }
    try:
        result = capture(vm, timeout_s=0.05, **params)[channel]
    except ConfigurationError:
        result = capture(vm, timeout_s=None, **params)[channel]
    samples = np.asarray(result.samples, dtype=float)
    low, high = samples.min(), samples.max()
    span = high - low
    if span < FULL_SCALE * 0.01:
        return None
    # A clipped trace spends many samples pinned at an extreme.
    pinned = ((samples <= low + 2).sum() + (samples >= high - 2).sum()) / len(samples)
    clipped = low <= 4 or high >= FULL_SCALE - 4 or pinned > 0.12
    counts_per_volt = span / (AWG_HIGH_V - AWG_LOW_V)
    return {
        "lo": lo,
        "hi": hi,
        "low_count": float(low),
        "high_count": float(high),
        "span": float(span),
        "clipped": bool(clipped),
        "counts_per_volt": float(counts_per_volt),
        # Where the ends of the count range sit, in volts, relative to the
        # generator's own 0 V. Inherits the generator amplitude assumption.
        "window_bottom_v": float(-low / counts_per_volt),
        "window_top_v": float((FULL_SCALE - low) / counts_per_volt),
    }


def main(argv=None):
    """Sweep converter settings and report the window each selects."""
    ap = argparse.ArgumentParser(description=__doc__)
    add_port_arguments(ap)
    ap.add_argument("-c", "--channel", default="B", choices=("A", "B"))
    args = ap.parse_args(argv)

    grid = [0.05, 0.15, 0.25, 0.35, 0.45]
    highs = [0.55, 0.65, 0.75, 0.85, 0.95]
    rows = []
    vm = VirtualMachine(Transport(SerialLink(resolve_port(ap, args))))
    try:
        vm.reset()
        print(f"revision: {vm.revision()}   channel: {args.channel}")
        print(f"generator {AWG_LOW_V:g}..{AWG_HIGH_V:g} V (nominal)\n")
        start_waveform(vm, 1000.0, Waveform.SINE, low_v=AWG_LOW_V, high_v=AWG_HIGH_V)
        try:
            print(
                f"  {'Lo':>6s} {'Hi':>6s} | {'0V@':>7s} {'3.3V@':>7s} {'span':>7s} "
                f"{'cnt/V':>8s} | {'window bottom':>13s} {'top':>8s} {'width':>8s}"
            )
            print("  " + "-" * 86)
            for lo, hi in itertools.product(grid, highs):
                row = measure(vm, args.channel, lo, hi)
                if row is None:
                    print(f"  {lo:6.3f} {hi:6.3f} | flat")
                    continue
                rows.append(row)
                flag = "  CLIPPED" if row["clipped"] else ""
                print(
                    f"  {lo:6.3f} {hi:6.3f} | {row['low_count']:7.0f} "
                    f"{row['high_count']:7.0f} {row['span']:7.0f} "
                    f"{row['counts_per_volt']:8.1f} | {row['window_bottom_v']:+13.2f} "
                    f"{row['window_top_v']:+8.2f} "
                    f"{row['window_top_v'] - row['window_bottom_v']:8.2f}"
                    f"{flag}"
                )
        finally:
            stop_waveform(vm)
    finally:
        vm.close()

    clean = [r for r in rows if not r["clipped"]]
    print(f"\n{len(clean)} of {len(rows)} settings usable (rest clipped)")
    if len(clean) < 6:
        return 1

    # Is the mapping affine in (lo, hi), and is there cross-coupling?
    design = np.array([[r["lo"], r["hi"], 1.0] for r in clean])
    for name in ("window_bottom_v", "window_top_v"):
        y = np.array([r[name] for r in clean])
        coef, *_ = np.linalg.lstsq(design, y, rcond=None)
        predicted = design @ coef
        rms = float(np.sqrt(np.mean((y - predicted) ** 2)))
        print(f"\n  {name} = {coef[0]:+.3f}*Lo {coef[1]:+.3f}*Hi {coef[2]:+.3f}")
        print(
            f"    fit RMS {rms:.4f} V over a {y.max() - y.min():.2f} V range "
            f"({100 * rms / max(y.max() - y.min(), 1e-9):.2f}%)"
        )
        print(
            f"    cross-term is {abs(coef[1] if 'bottom' in name else coef[0]):.3f} "
            f"vs primary {abs(coef[0] if 'bottom' in name else coef[1]):.3f}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
