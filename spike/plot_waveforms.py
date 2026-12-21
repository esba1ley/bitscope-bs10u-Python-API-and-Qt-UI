#!/usr/bin/env python3
"""Capture every generator shape and plot it against the shape asked for.

Requires the generator jumpered to an analog input.

Each panel overlays the captured waveform on the reference shape. The reference
is aligned by circular cross-correlation and scaled to the measurement, because
Phase 3 yields raw counts rather than volts and the trigger fixes phase only to
within its own filter --- neither is what these plots are about. What they show
is **shape**.

The device's ``EXPONENTIAL`` built-in has no documented definition, so it is
plotted measured-only rather than against a guessed reference.
"""

import argparse
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from _port import add_port_arguments, resolve_port

from bitscope import SerialLink, Transport, VirtualMachine, Waveform
from bitscope.capture import ConfigurationError, capture
from bitscope.generator import (
    sawtooth_table,
    sine_table,
    square_table,
    start_waveform,
    stop_waveform,
    triangle_table,
)

F0 = 1000.0
CYCLES = 3


def shapes():
    """Return (label, what to drive, reference table or None) for each shape."""
    return [
        ("built-in SINE", Waveform.SINE, sine_table()),
        ("built-in TRIANGLE", Waveform.TRIANGLE, triangle_table()),
        ("built-in SQUARE", Waveform.SQUARE, square_table()),
        ("built-in EXPONENTIAL", Waveform.EXPONENTIAL, None),
        ("custom triangle_table()", triangle_table(), triangle_table()),
        (
            "custom triangle_table(symmetry=0.2)",
            triangle_table(symmetry=0.2),
            triangle_table(symmetry=0.2),
        ),
        ("custom sawtooth_table()", sawtooth_table(), sawtooth_table()),
        ("custom square_table(duty=0.25)", square_table(duty=0.25), square_table(duty=0.25)),
    ]


def grab(vm, shape, channel):
    """Drive one shape and capture a few cycles of it."""
    plan = start_waveform(vm, F0, shape, low_v=0.0, high_v=3.3, min_samples=10)
    try:
        params = {
            "channels": (channel,),
            "period_s": CYCLES / plan.actual_frequency_hz,
            "nsamples": 1500,
            "trigger_level": 0.5,
            "awg_running": True,
        }
        try:
            return plan, capture(vm, timeout_s=0.05, **params)[channel]
        except ConfigurationError:
            return plan, capture(vm, timeout_s=None, **params)[channel]
    finally:
        stop_waveform(vm)


def align(measured, reference_table, samples_per_cycle):
    """Resample and circularly shift a reference table onto the measurement.

    Returns
    -------
    numpy.ndarray
        The reference, normalised to [0, 1] and aligned in phase with
        ``measured``.
    """
    n = len(measured)
    phase = (np.arange(n) / samples_per_cycle) % 1.0
    table = np.asarray(reference_table, dtype=float)
    resampled = np.interp(phase, np.arange(len(table)) / len(table), table, period=1.0)

    norm_m = (measured - measured.min()) / max(np.ptp(measured), 1e-9)
    norm_r = (resampled - resampled.min()) / max(np.ptp(resampled), 1e-9)
    # Circular cross-correlation picks the shift; the reference is periodic.
    spectrum = np.fft.rfft(norm_m - norm_m.mean()) * np.conj(
        np.fft.rfft(norm_r - norm_r.mean())
    )
    shift = int(np.argmax(np.fft.irfft(spectrum, n)))
    return np.roll(norm_r, shift)


def main(argv=None):
    """Capture every shape and write a comparison grid."""
    ap = argparse.ArgumentParser(description=__doc__)
    add_port_arguments(ap)
    ap.add_argument("-c", "--channel", default="B", choices=("A", "B"))
    ap.add_argument("-o", "--output", default="docs/_static/phase3_waveforms.png")
    args = ap.parse_args(argv)

    captured = []
    vm = VirtualMachine(Transport(SerialLink(resolve_port(ap, args))))
    try:
        vm.reset()
        revision = vm.revision()
        print(f"revision: {revision}   channel: {args.channel}\n")
        for label, shape, reference in shapes():
            plan, result = grab(vm, shape, args.channel)
            samples = np.asarray(result.samples, dtype=float)
            per_cycle = result.sample_rate_sa_per_s / plan.actual_frequency_hz
            error = None
            if reference is not None:
                aligned = align(samples, reference, per_cycle)
                norm = (samples - samples.min()) / max(np.ptp(samples), 1e-9)
                error = float(np.sqrt(np.mean((norm - aligned) ** 2)) * 100)
            else:
                aligned = None
            captured.append((label, samples, aligned, per_cycle, result, error))
            span = np.ptp(samples)
            print(
                f"  {label:36s} span {span:6.0f} counts  "
                f"{per_cycle:5.1f} samples/cycle"
                + (
                    f"  shape error {error:.2f}% of span"
                    if error is not None
                    else "  (no reference)"
                )
            )
    finally:
        vm.close()

    fig, axes = plt.subplots(4, 2, figsize=(13, 11), sharex=True)
    fig.suptitle(
        f"BitScope {revision} - generator shapes captured on CH{args.channel} "
        f"at {F0:g} Hz\nmeasured against the shape requested",
        fontsize=12,
    )
    for ax, (label, samples, aligned, per_cycle, _result, error) in zip(
        axes.ravel(), captured, strict=True
    ):
        cycles_axis = np.arange(len(samples)) / per_cycle
        norm = (samples - samples.min()) / max(np.ptp(samples), 1e-9)
        if aligned is not None:
            ax.plot(
                cycles_axis, aligned, color="#ff7f0e", lw=2.0, alpha=0.55, label="requested"
            )
        ax.plot(cycles_axis, norm, color="#1f77b4", lw=1.0, label="measured")
        ax.set_title(label, fontsize=9.5, loc="left")
        ax.set_ylim(-0.08, 1.08)
        ax.set_xlim(0, CYCLES)
        ax.grid(alpha=0.3)
        ax.legend(loc="upper right", fontsize=7.5, framealpha=0.9)
        if error is not None:
            ax.text(
                0.015,
                0.06,
                f"shape error {error:.2f}% of span",
                transform=ax.transAxes,
                fontsize=7.5,
                color="#555555",
            )
    for ax in axes[-1]:
        ax.set_xlabel("cycles")
    for row in axes:
        row[0].set_ylabel("normalised")

    fig.text(
        0.01,
        0.006,
        "Amplitude is normalised and phase aligned by cross-correlation: Phase 3 yields raw "
        "counts, not volts, and these plots are about shape. EXPONENTIAL has no documented "
        "definition, so no reference is drawn for it.",
        fontsize=7.5,
        color="#555555",
    )
    fig.tight_layout(rect=(0, 0.025, 1, 0.945))
    fig.savefig(args.output, dpi=130)
    print(f"\nwritten to {args.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
