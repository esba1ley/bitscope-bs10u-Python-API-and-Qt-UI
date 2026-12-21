#!/usr/bin/env python3
"""Sweep the generator across frequency and plot the loopback response.

Requires the generator jumpered to an analog input.

This measures the **whole loop** --- DAC, output stage, wiring, input path, ADC
--- not the instrument's input bandwidth. Two limits make that unavoidable:

* The generator tops out near 100 kHz (primary clock / minimum divider /
  samples per cycle), three orders of magnitude below the 100 MHz analog
  bandwidth, so most of the instrument's range is simply unreachable from here.
* With only one signal and no independent reference, generator rolloff and
  input rolloff cannot be told apart. Neither can phase be measured: the capture
  is trigger-aligned to the signal itself, so there is nothing to measure phase
  *against*. Magnitude only.

A further confound at the top end: the generator reconstructs each cycle from
fewer buffer samples as frequency rises, so a sinc-shaped rolloff is expected
from the reconstruction alone, independent of any analog response.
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
from bitscope.errors import BitScopeError
from bitscope.generator import WaveformError, start_waveform, stop_waveform

#: Conventional limits of human hearing. The upper bound is nominal --- adult
#: hearing typically rolls off well below it.
AUDIBLE_LOW, AUDIBLE_HIGH = 20.0, 20e3


def fit_amplitude(samples, sample_rate, frequency):
    """Least-squares amplitude of a known-frequency sinusoid, in counts."""
    t = np.arange(len(samples)) / sample_rate
    omega = 2 * np.pi * frequency
    design = np.column_stack([np.sin(omega * t), np.cos(omega * t), np.ones_like(t)])
    (a, b, _), *_ = np.linalg.lstsq(design, samples, rcond=None)
    return float(np.hypot(a, b))


#: Macro mode needs ClockTicks between 40 and 16384, which bounds the capture
#: rate to roughly 2.4 kSa/s .. 1 MSa/s.
MACRO_RATE_MIN, MACRO_RATE_MAX = 40e6 / 16384, 40e6 / 40


def measure(vm, frequency, channel, cycles=10, samples_per_cycle=60):
    """Drive one frequency and return its fitted amplitude as a fraction of full scale.

    Pins the capture to Macro mode throughout. Letting the planner pick freely
    changes mode across a sweep, and the mode affects the measured amplitude ---
    AnalogShot under-reads a 100 kHz sine by ~2.3 dB against Macro --- which
    would otherwise be mistaken for analog rolloff.
    """
    min_samples = 50 if frequency <= 8e3 else (20 if frequency <= 40e3 else 10)
    plan = start_waveform(
        vm, frequency, Waveform.SINE, low_v=0.0, high_v=3.3, min_samples=min_samples
    )
    try:
        f = plan.actual_frequency_hz
        # Choose samples/cycle so the resulting rate keeps us inside Macro.
        spc = min(max(samples_per_cycle, MACRO_RATE_MIN / f), MACRO_RATE_MAX / f)
        spc = max(spc, 10.0)
        n = int(min(cycles * spc, 6000))
        period_s = n / (f * spc)
        grab = {
            "channels": (channel,),
            "period_s": period_s,
            "nsamples": n,
            "trigger_level": 0.5,
            "awg_running": True,
        }
        try:
            result = capture(vm, timeout_s=0.05, **grab)[channel]
        except ConfigurationError:
            # A long capture window overruns the auto-trigger counter. The
            # signal is present, so waiting indefinitely is safe here.
            result = capture(vm, timeout_s=None, **grab)[channel]
        if result.plan.mode.trace_mode.name != "Macro":
            raise BitScopeError(
                f"wanted Macro, planner chose {result.plan.mode.trace_mode.name} at {f:.0f} Hz"
            )
        samples = np.asarray(result.samples, dtype=float)
        amplitude = fit_amplitude(
            samples, result.sample_rate_sa_per_s, plan.actual_frequency_hz
        )
        return {
            "frequency": plan.actual_frequency_hz,
            "amplitude": amplitude / result.full_scale,
            "span": (samples.max() - samples.min()) / result.full_scale,
            "mode": result.plan.mode.trace_mode.name,
            "width": result.sample_width,
            "rate": result.sample_rate_sa_per_s,
            "cause": result.cause.name,
            "per_cycle": result.sample_rate_sa_per_s / plan.actual_frequency_hz,
        }
    finally:
        stop_waveform(vm)


def main(argv=None):
    """Sweep, measure, and write a magnitude response plot."""
    ap = argparse.ArgumentParser(description=__doc__)
    add_port_arguments(ap)
    ap.add_argument("-c", "--channel", default="B", choices=("A", "B"))
    ap.add_argument("--low", type=float, default=20.0)
    ap.add_argument("--high", type=float, default=100e3)
    ap.add_argument("-n", "--points", type=int, default=36)
    ap.add_argument("-o", "--output", default="docs/_static/phase3_loopback_response.png")
    args = ap.parse_args(argv)

    targets = np.logspace(np.log10(args.low), np.log10(args.high), args.points)
    rows = []
    vm = VirtualMachine(Transport(SerialLink(resolve_port(ap, args))))
    try:
        vm.reset()
        revision = vm.revision()
        print(f"revision: {revision}   channel: {args.channel}\n")
        print(
            f"  {'f (Hz)':>10s} {'amp':>8s} {'dB':>7s} {'mode':>12s} "
            f"{'w':>2s} {'Sa/s':>10s} {'s/cyc':>7s}  cause"
        )
        print("  " + "-" * 72)
        for target in targets:
            try:
                row = measure(vm, float(target), args.channel)
            except (WaveformError, BitScopeError) as exc:
                print(f"  {target:10.1f}  -- {type(exc).__name__}: {str(exc)[:44]}")
                vm.reset()
                continue
            rows.append(row)
            print(
                f"  {row['frequency']:10.1f} {row['amplitude']:8.5f} "
                f"{20 * np.log10(row['amplitude']):7.2f} {row['mode']:>12s} "
                f"{row['width']:2d} {row['rate']:10,.0f} "
                f"{row['per_cycle']:7.1f}  {row['cause']}"
            )
    finally:
        vm.close()

    if not rows:
        print("no usable points")
        return 1

    freq = np.array([r["frequency"] for r in rows])
    amp = np.array([r["amplitude"] for r in rows])
    # Reference to the median of the decade around 1 kHz, where the loop is flat.
    flat = (freq >= 200) & (freq <= 5000)
    reference = np.median(amp[flat]) if flat.any() else amp[0]
    db = 20 * np.log10(amp / reference)

    fig, axes = plt.subplots(
        2, 1, figsize=(11, 7.5), sharex=True, gridspec_kw={"height_ratios": [3, 1]}
    )
    fig.suptitle(
        f"BitScope {revision} - AWG loopback magnitude response into CH{args.channel}\n"
        "whole loop: DAC, output stage, wiring, input path, ADC",
        fontsize=11,
    )
    audible = (freq >= AUDIBLE_LOW) & (freq <= AUDIBLE_HIGH)
    ripple = (db[audible].max() - db[audible].min()) if audible.any() else float("nan")

    ax = axes[0]
    for panel in axes:
        panel.axvspan(AUDIBLE_LOW, AUDIBLE_HIGH, color="#ff7f0e", alpha=0.10, zorder=0)
        panel.axvline(AUDIBLE_LOW, color="#ff7f0e", lw=0.8, alpha=0.6, zorder=0)
        panel.axvline(AUDIBLE_HIGH, color="#ff7f0e", lw=0.8, alpha=0.6, zorder=0)
    ax.semilogx(freq, db, "o-", color="#1f77b4", ms=4, lw=1.2, zorder=3)
    ax.axhline(0, color="k", lw=0.6)
    ax.axhline(-3, color="#d62728", ls="--", lw=0.9, label="-3 dB")
    ax.axvspan(
        np.nan,
        np.nan,
        color="#ff7f0e",
        alpha=0.25,
        label=f"human audible range, 20 Hz - 20 kHz  ({ripple:.2f} dB peak-to-peak)",
    )
    ax.text(
        0.42,
        0.92,
        f"human audible range\nflat to {ripple:.2f} dB peak-to-peak",
        transform=ax.transAxes,
        ha="center",
        va="top",
        fontsize=9,
        color="#c05a00",
        linespacing=1.4,
    )
    ax.set_ylabel("relative magnitude (dB)")
    ax.grid(which="both", alpha=0.3)
    ax.legend(loc="lower left", fontsize=8)

    ax = axes[1]
    ax.semilogx(freq, [r["per_cycle"] for r in rows], "s-", color="#2ca02c", ms=3, lw=1)
    ax.axhline(10, color="#888888", ls=":", lw=0.8)
    ax.set_ylabel("capture\nsamples/cycle")
    ax.set_xlabel("frequency (Hz)")
    ax.set_yscale("log")
    ax.grid(which="both", alpha=0.3)

    fig.text(
        0.01,
        0.005,
        "NOT the instrument's 100 MHz input bandwidth: the generator ceiling is ~100 kHz, "
        "and with one signal and no independent reference, generator rolloff cannot be "
        "separated from input rolloff. Phase is unmeasurable here - the capture is "
        "trigger-aligned to the signal itself.",
        fontsize=7.5,
        color="#555555",
    )
    fig.tight_layout(rect=(0, 0.03, 1, 0.94))
    fig.savefig(args.output, dpi=140)
    print(f"\nreference level taken from {flat.sum()} points between 200 Hz and 5 kHz")
    print(f"written to {args.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
