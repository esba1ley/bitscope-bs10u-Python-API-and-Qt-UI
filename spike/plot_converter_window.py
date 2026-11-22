#!/usr/bin/env python3
"""Plot the mapping from converter registers to the input window they select.

Requires the generator jumpered to an analog input.

Sweeps ``ConverterLo`` and ``ConverterHi`` and measures where the generator's
0 V and 3.3 V rails land, which fixes the window each setting selects. The point
of the figure is that both registers lie on **one** line: they are the same
affine map applied to opposite ends of a continuous window, not selectors for
discrete ranges.
"""

import argparse
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from _port import add_port_arguments, resolve_port

from bitscope import SerialLink, Transport, VirtualMachine, Waveform
from bitscope.calibrate import calibration_for
from bitscope.capture import ConfigurationError, capture
from bitscope.generator import start_waveform, stop_waveform

FS = 65535
AWG_HIGH = 3.3


def measure(vm, lo, hi, channel):
    """Return the window a setting selects, or None if unusable."""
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
    s = np.asarray(result.samples, dtype=float)
    low, high = s.min(), s.max()
    if high - low < FS * 0.01:
        return None
    pinned = ((s <= low + 2).sum() + (s >= high - 2).sum()) / len(s)
    if low <= 4 or high >= FS - 4 or pinned > 0.12:
        return None
    counts_per_volt = (high - low) / AWG_HIGH
    return -low / counts_per_volt, (FS - low) / counts_per_volt


def main(argv=None):
    """Sweep, fit and plot the converter window mapping."""
    ap = argparse.ArgumentParser(description=__doc__)
    add_port_arguments(ap)
    ap.add_argument("-c", "--channel", default="B", choices=("A", "B"))
    ap.add_argument("-o", "--output", default="docs/_static/phase4_converter_window.png")
    args = ap.parse_args(argv)

    lo_pts, hi_pts, clamp_pts = [], [], []
    vm = VirtualMachine(Transport(SerialLink(resolve_port(ap, args))))
    try:
        vm.reset()
        revision = vm.revision()
        cal = calibration_for(vm.model())
        start_waveform(vm, 1000.0, Waveform.SINE, low_v=0.0, high_v=AWG_HIGH)
        try:
            for lo in np.arange(0.02, 0.41, 0.02):  # spans clamp, knee and linear region
                out = measure(vm, float(lo), 0.90, args.channel)
                if out is None:
                    continue
                (clamp_pts if lo < cal.lo_min else lo_pts).append((float(lo), out[0]))
            for hi in np.arange(0.55, 0.96, 0.025):
                out = measure(vm, 0.15, float(hi), args.channel)
                if out is not None:
                    hi_pts.append((float(hi), out[1]))
        finally:
            stop_waveform(vm)
    finally:
        vm.close()

    def fit(pts):
        x = np.array([p[0] for p in pts])
        y = np.array([p[1] for p in pts])
        design = np.column_stack([x, np.ones_like(x)])
        (m, c), *_ = np.linalg.lstsq(design, y, rcond=None)
        return m, c, float(np.sqrt(np.mean((y - design @ [m, c]) ** 2)))

    ml, cl, rl = fit(lo_pts)
    mh, ch_, rh = fit(hi_pts)
    print(f"  ConverterLo -> bottom : v = {ml:+7.3f}*n {cl:+7.3f}   RMS {rl:.4f} V")
    print(f"  ConverterHi -> top    : v = {mh:+7.3f}*n {ch_:+7.3f}   RMS {rh:.4f} V")
    print(f"  slope agreement {100 * abs(ml - mh) / ((ml + mh) / 2):.2f} %")

    fig, axes = plt.subplots(1, 2, figsize=(14, 5.6))
    fig.suptitle(
        f"BitScope {revision} - ConverterLo/ConverterHi select a continuous input window",
        fontsize=12,
    )

    ax = axes[0]
    grid = np.linspace(0.0, 1.0, 50)
    ax.plot(
        grid,
        cal.scale_v * grid + cal.offset_v,
        color="#888888",
        lw=1.0,
        ls="--",
        label=f"common fit  v = {cal.scale_v:.2f}n {cal.offset_v:+.2f}",
    )
    ax.plot(
        *zip(*lo_pts, strict=True),
        "o",
        color="#1f77b4",
        ms=5,
        label=f"ConverterLo → window bottom  ({ml:.2f}n {cl:+.2f})",
    )
    ax.plot(
        *zip(*hi_pts, strict=True),
        "s",
        color="#2ca02c",
        ms=5,
        label=f"ConverterHi → window top  ({mh:.2f}n {ch_:+.2f})",
    )
    if clamp_pts:
        ax.plot(
            *zip(*clamp_pts, strict=True),
            "x",
            color="#d62728",
            ms=7,
            label=f"below the clamp (Lo < {cal.lo_min}) — pinned",
        )
    ax.axvspan(0, cal.lo_min, color="#d62728", alpha=0.08)
    ax.set_xlabel("converter register value")
    ax.set_ylabel("window edge (V)")
    ax.set_title("Both registers lie on one line", loc="left", fontsize=10)
    ax.grid(alpha=0.3)
    ax.legend(fontsize=8, loc="upper left")

    ax = axes[1]
    examples = [(-4.0, 8.0), (-2.0, 5.0), (-1.0, 4.5), (0.0, 3.3), (1.0, 2.5)]
    for row, (low, high) in enumerate(examples):
        lo, hi = cal.settings_for(low, high)
        bottom, top = cal.window(lo, hi)
        ax.barh(row, top - bottom, left=bottom, height=0.55, color="#1f77b4", alpha=0.35)
        ax.text(
            top + 0.25,
            row,
            f"Lo={lo:.3f}  Hi={hi:.3f}   {(top - bottom) / FS * 1e6:.1f} µV/count",
            va="center",
            fontsize=8,
        )
    ax.axvspan(0.0, AWG_HIGH, color="#ff7f0e", alpha=0.18, zorder=0)
    ax.text(
        AWG_HIGH / 2,
        -0.62,
        "generator 0-3.3 V",
        ha="center",
        va="top",
        fontsize=8,
        color="#c05a00",
    )
    ax.set_yticks(range(len(examples)))
    ax.set_yticklabels([f"{lo:+g} .. {hi:+g} V" for lo, hi in examples], fontsize=9)
    ax.set_xlabel("volts")
    ax.set_title("Any window inside the range is selectable", loc="left", fontsize=10)
    ax.set_xlim(-7, 15)
    ax.set_ylim(-0.9, len(examples) - 0.35)
    ax.grid(axis="x", alpha=0.3)

    fig.text(
        0.01,
        0.01,
        "There are no discrete ranges: bitlib's four 'ranges' must be host-side presets over "
        "these two registers. The absolute voltage scale still rests on an assumed 3.3 V "
        "generator amplitude and is marked PROVISIONAL.",
        fontsize=7.5,
        color="#555555",
    )
    fig.tight_layout(rect=(0, 0.035, 1, 0.94))
    fig.savefig(args.output, dpi=135)
    print(f"\nwritten to {args.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
