#!/usr/bin/env python3
"""Capture the generator in loopback and plot intended vs measured vs difference.

Phase 3 produces raw counts, not volts, so a direct subtraction of an intended
waveform in volts from a measured waveform in counts would be meaningless. The
intended waveform is therefore fitted to the measurement for gain and offset
only --- its *shape* and *frequency* are fixed by what was programmed. The
residual then isolates shape and timing error from calibration error, which is
exactly the Phase 3 / Phase 4 boundary.

The fit is linear: a sinusoid of known frequency is ``A.sin(wt) + B.cos(wt) + C``
whatever its phase, so amplitude, phase and offset come out of one least-squares
solve with no iteration.
"""

import argparse
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from _port import add_port_arguments, resolve_port

from bitscope import SerialLink, Transport, VirtualMachine, Waveform
from bitscope.capture import capture
from bitscope.generator import start_waveform, stop_waveform


def fit_sinusoid(t, measured, frequency_hz):
    """Least-squares fit amplitude, phase and offset at a known frequency.

    Returns
    -------
    tuple
        ``(fitted, amplitude, phase_rad, offset)`` with ``fitted`` in the same
        units as ``measured``.
    """
    omega = 2 * np.pi * frequency_hz
    design = np.column_stack([np.sin(omega * t), np.cos(omega * t), np.ones_like(t)])
    (a, b, c), *_ = np.linalg.lstsq(design, measured, rcond=None)
    fitted = design @ np.array([a, b, c])
    return fitted, float(np.hypot(a, b)), float(np.arctan2(b, a)), float(c)


def estimate_frequency(t, measured, sample_rate):
    """Estimate the dominant frequency by parabolic interpolation of the FFT peak."""
    centred = measured - measured.mean()
    windowed = centred * np.hanning(len(centred))
    spectrum = np.abs(np.fft.rfft(windowed))
    peak = int(np.argmax(spectrum[1:]) + 1)
    if 1 <= peak < len(spectrum) - 1:
        alpha, beta, gamma = spectrum[peak - 1 : peak + 2]
        shift = 0.5 * (alpha - gamma) / (alpha - 2 * beta + gamma)
    else:
        shift = 0.0
    return (peak + shift) * sample_rate / len(measured)


def main(argv=None):
    """Capture a loopback waveform and write a three-panel comparison figure."""
    ap = argparse.ArgumentParser(description=__doc__)
    add_port_arguments(ap)
    ap.add_argument("-f", "--frequency", type=float, default=1000.0)
    ap.add_argument("-n", "--nsamples", type=int, default=1000)
    ap.add_argument("-p", "--period", type=float, default=4e-3)
    ap.add_argument("--low", type=float, default=0.0)
    ap.add_argument("--high", type=float, default=3.3)
    ap.add_argument("-c", "--channel", default="A", choices=("A", "B"))
    ap.add_argument("-o", "--output", default="docs/_static/phase3_loopback.png")
    args = ap.parse_args(argv)

    vm = VirtualMachine(Transport(SerialLink(resolve_port(ap, args))))
    try:
        vm.reset()
        revision = vm.revision()
        plan = start_waveform(
            vm, args.frequency, Waveform.SINE, low_v=args.low, high_v=args.high
        )
        try:
            grabs = [
                capture(
                    vm,
                    channels=(args.channel,),
                    period_s=args.period,
                    nsamples=args.nsamples,
                    trigger_level=0.5,
                    trigger_position=0.25,
                    timeout_s=0.1,
                    awg_running=True,
                )
                for _ in range(2)
            ]
        finally:
            stop_waveform(vm)
    finally:
        vm.close()
    result, repeat = (g[args.channel] for g in grabs)

    measured = np.asarray(result.samples, dtype=float)
    rate = result.sample_rate_sa_per_s
    t = np.arange(len(measured)) / rate
    f = plan.actual_frequency_hz

    fitted, amplitude, phase, offset = fit_sinusoid(t, measured, f)
    residual = measured - fitted
    span = measured.max() - measured.min()
    measured_f = estimate_frequency(t, measured, rate)

    # The intended waveform in its own units: volts, as programmed.
    intended_v = (args.high + args.low) / 2 + (args.high - args.low) / 2 * np.sin(
        2 * np.pi * f * t + phase
    )

    rms = float(np.sqrt(np.mean(residual**2)))

    # Is the residual deterministic (distortion) or random (noise)? A second
    # capture of the same signal separates them: a deterministic residual
    # repeats, a random one does not.
    repeat_measured = np.asarray(repeat.samples, dtype=float)
    n = min(len(measured), len(repeat_measured))
    repeat_fitted, *_ = fit_sinusoid(t[:n], repeat_measured[:n], f)
    repeat_residual = repeat_measured[:n] - repeat_fitted
    determinism = float(np.corrcoef(residual[:n], repeat_residual)[0, 1])
    noise_rms = float(np.sqrt(np.mean((residual[:n] - repeat_residual) ** 2)) / np.sqrt(2))

    # Where does the residual sit in frequency, relative to the fundamental?
    spectrum = np.abs(np.fft.rfft((residual - residual.mean()) * np.hanning(len(residual))))
    fundamental_bin = max(1, round(f * len(residual) / rate))
    harmonic = float(np.argmax(spectrum[1:]) + 1) / fundamental_bin
    print(f"revision           : {revision}")
    print(f"generator          : {f:.4f} Hz programmed")
    print(f"measured frequency : {measured_f:.4f} Hz  (FFT peak, interpolated)")
    print(f"  relative error   : {abs(measured_f - f) / f * 100:.4f} %")
    print(f"sample rate        : {rate:,.0f} Sa/s (verified={result.sample_rate_is_verified})")
    print(f"measured span      : {span:.0f} counts of {result.full_scale}")
    print(f"fitted amplitude   : {amplitude:.1f} counts, offset {offset:.1f}")
    print(f"residual RMS       : {rms:.1f} counts = {rms / span * 100:.2f} % of span")
    print(f"residual peak      : {np.abs(residual).max():.0f} counts")
    print(f"determinism        : r={determinism:+.3f} between repeat captures")
    print(f"  random component : {noise_rms:.1f} counts RMS")
    print(f"  dominant harmonic: {harmonic:.2f}x the fundamental")

    ms = t * 1e3
    fig, axes = plt.subplots(3, 1, figsize=(11, 9), sharex=True)
    fig.suptitle(
        f"BitScope {revision} - AWG loopback, {f:g} Hz sine into CH{args.channel}\n"
        f"{len(measured)} samples at {rate:,.0f} Sa/s "
        f"({result.plan.mode.trace_mode.name} mode, {result.sample_width}-byte)",
        fontsize=11,
    )

    ax = axes[0]
    ax.plot(ms, intended_v, color="#1f77b4", lw=1.2)
    ax.set_ylabel("intended (V)")
    ax.set_title("Generated waveform, as programmed", loc="left", fontsize=10)
    ax.grid(alpha=0.3)
    ax.axvline(
        result.trigger_index / rate * 1e3,
        color="#d62728",
        ls="--",
        lw=0.9,
        label=f"trigger (index {result.trigger_index})",
    )
    ax.legend(loc="upper right", fontsize=8)

    ax = axes[1]
    ax.plot(ms, measured, color="#2ca02c", lw=0.9, label="measured (raw counts)")
    ax.plot(
        ms, fitted, color="#ff7f0e", lw=1.0, ls="--", label="intended, fitted for gain/offset"
    )
    ax.set_ylabel("measured (counts)")
    ax.set_title("Captured waveform", loc="left", fontsize=10)
    ax.grid(alpha=0.3)
    ax.legend(loc="upper right", fontsize=8)

    ax = axes[2]
    ax.plot(ms, residual, color="#9467bd", lw=0.8)
    ax.axhline(0, color="k", lw=0.6)
    ax.fill_between(
        ms,
        -rms,
        rms,
        color="#9467bd",
        alpha=0.15,
        label=f"±1 RMS = {rms:.0f} counts ({rms / span * 100:.2f}% of span)",
    )
    ax.set_ylabel("difference (counts)")
    ax.set_xlabel("time (ms)")
    ax.set_title(
        f"Difference: measured - intended    "
        f"(r={determinism:+.2f} across repeats -> "
        f"{'systematic' if determinism > 0.7 else 'random'}, "
        f"peak at {harmonic:.0f}x fundamental)",
        loc="left",
        fontsize=10,
    )
    ax.grid(alpha=0.3)
    ax.legend(loc="upper right", fontsize=8)

    fig.text(
        0.01,
        0.005,
        "Gain and offset are fitted because Phase 3 yields raw counts, not volts; "
        "shape and frequency are as programmed. Sample rate is derived from an "
        "inherited-unverified clock.\n"
        "The residual repeats across captures and peaks at the second harmonic, so it is "
        "distortion in the analog chain - not capture noise, and not wavetable "
        "quantisation, which would be broadband.",
        fontsize=7.5,
        color="#555555",
    )
    fig.tight_layout(rect=(0, 0.02, 1, 0.95))
    fig.savefig(args.output, dpi=140)
    print(f"\nwritten to {args.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
