#!/usr/bin/env python3
"""Capture single- and multi-tone signals and compare their FFT and PSD.

Requires the generator jumpered to an analog input.

The generator plays a wavetable, so superimposed tones are produced by writing
one period of their **greatest common divisor** and letting each tone occupy a
whole number of cycles within it:

===========================  ============  ==========================
Tones (Hz)                   Fundamental   Cycles in the 1024-point table
===========================  ============  ==========================
1000                         1000 Hz       1
1000, 1500                    500 Hz       2, 3
1000, 1500, 225                25 Hz       40, 60, 9
===========================  ============  ==========================

The last case is the demanding one: the 1.5 kHz component gets only ~17 table
points per cycle, so its reconstruction is coarse and some harmonic content is
expected.
"""

import argparse
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from _port import add_port_arguments, resolve_port
from scipy import signal

from bitscope import SerialLink, Transport, VirtualMachine
from bitscope.capture import ConfigurationError, capture
from bitscope.generator import start_waveform, stop_waveform

CASES = [
    ("one tone", [1000.0]),
    ("two tones", [1000.0, 1500.0]),
    ("three tones", [1000.0, 1500.0, 225.0]),
]


def wavetable(tones, size=1024, headroom=0.95):
    """Build one period of the summed tones, normalised into [0, 1).

    Returns
    -------
    tuple
        ``(fundamental_hz, table)``. The fundamental is the greatest common
        divisor of the tones, which is the period the table must hold.
    """
    fundamental = int(np.gcd.reduce([round(f) for f in tones]))
    phase = np.arange(size) / size
    summed = sum(np.sin(2 * np.pi * (f / fundamental) * phase) for f in tones)
    summed = summed / np.abs(summed).max()
    return fundamental, 0.5 + 0.5 * headroom * summed


def grab(vm, channel, fundamental, table, period_s=80e-3, nsamples=6000):
    """Drive a wavetable and capture it."""
    start_waveform(vm, fundamental, table, low_v=0.0, high_v=3.3, min_samples=10)
    try:
        params = {
            "channels": (channel,),
            "period_s": period_s,
            "nsamples": nsamples,
            "trigger_level": 0.5,
            "awg_running": True,
        }
        try:
            return capture(vm, timeout_s=0.05, **params)[channel]
        except ConfigurationError:
            return capture(vm, timeout_s=None, **params)[channel]
    finally:
        stop_waveform(vm)


def spectrum(samples, rate):
    """Single-sided FFT magnitude in dB relative to the largest component."""
    centred = samples - samples.mean()
    window = np.hanning(len(centred))
    # Coherent gain correction so amplitudes stay comparable between windows.
    mag = np.abs(np.fft.rfft(centred * window)) / (window.sum() / 2)
    freq = np.fft.rfftfreq(len(centred), 1 / rate)
    return freq, 20 * np.log10(np.maximum(mag, 1e-12) / mag.max())


def peaks(freq, db, count, floor_db=-40.0, min_separation_hz=50.0):
    """Return the strongest spectral peaks above a floor, by descending level."""
    found = []
    for index in np.argsort(db)[::-1]:
        if db[index] < floor_db:
            break
        if all(abs(freq[index] - f) > min_separation_hz for f, _ in found):
            found.append((float(freq[index]), float(db[index])))
        if len(found) >= count:
            break
    return sorted(found)


def quality(freq, db, tones, guard_hz=40.0):
    """Spurious-free dynamic range and noise floor, in dB.

    SFDR is measured against the largest component that is *not* one of the
    intended tones; the noise floor is the median level away from them.
    """
    away = np.ones_like(freq, dtype=bool)
    away[freq < 100] = False
    for tone in tones:
        away &= np.abs(freq - tone) > guard_hz
    if not away.any():
        return float("nan"), float("nan")
    return float(-db[away].max()), float(np.median(db[away]))


def main(argv=None):
    """Capture each case, analyse it, and write a 3x3 comparison figure."""
    ap = argparse.ArgumentParser(description=__doc__)
    add_port_arguments(ap)
    ap.add_argument("-c", "--channel", default="B", choices=("A", "B"))
    ap.add_argument("-o", "--output", default="docs/_static/phase3_spectra.png")
    args = ap.parse_args(argv)

    results = []
    vm = VirtualMachine(Transport(SerialLink(resolve_port(ap, args))))
    try:
        vm.reset()
        revision = vm.revision()
        print(f"revision: {revision}   channel: {args.channel}\n")
        for label, tones in CASES:
            fundamental, table = wavetable(tones)
            result = grab(vm, args.channel, fundamental, table)
            samples = np.asarray(result.samples, dtype=float)
            rate = result.sample_rate_sa_per_s
            freq, db = spectrum(samples, rate)
            psd_f, psd = signal.welch(samples - samples.mean(), fs=rate, nperseg=2048)
            psd_db = 10 * np.log10(np.maximum(psd, 1e-12) / psd.max())
            detected = peaks(freq, db, len(tones))
            sfdr, floor = quality(freq, db, tones)

            print(
                f"  {label}: fundamental {fundamental} Hz, "
                f"{len(samples)} samples at {rate:,.0f} Sa/s, "
                f"resolution {rate / len(samples):.1f} Hz"
            )
            for intended in sorted(tones):
                nearest = min(detected, key=lambda p: abs(p[0] - intended), default=None)
                if nearest is None:
                    print(f"      {intended:7.1f} Hz -> NOT FOUND")
                    continue
                print(
                    f"      {intended:7.1f} Hz -> {nearest[0]:7.1f} Hz  "
                    f"({nearest[0] - intended:+5.1f} Hz, {nearest[1]:+6.1f} dB)"
                )
            print(
                f"      SFDR {sfdr:5.1f} dB   median noise floor {floor:6.1f} dB   "
                f"span {samples.max() - samples.min():.0f} counts"
            )
            results.append((label, tones, samples, rate, freq, db, psd_f, psd_db, detected))
            print()
    finally:
        vm.close()

    fig, axes = plt.subplots(3, 3, figsize=(15, 10))
    fig.suptitle(
        f"BitScope {revision} - generated multi-tone signals captured on CH{args.channel}",
        fontsize=12,
    )
    for row, (label, tones, samples, rate, freq, db, psd_f, psd_db, detected) in enumerate(
        results
    ):
        tone_text = " + ".join(f"{t:g} Hz" for t in sorted(tones))

        ax = axes[row][0]
        span_ms = 8.0
        n = int(min(len(samples), span_ms * 1e-3 * rate))
        ax.plot(np.arange(n) / rate * 1e3, samples[:n], lw=0.8, color="#1f77b4")
        ax.set_ylabel(f"{label}\ncounts")
        ax.grid(alpha=0.3)
        if row == 0:
            ax.set_title("time domain (first 8 ms)", fontsize=10)
        if row == 2:
            ax.set_xlabel("time (ms)")

        ax = axes[row][1]
        ax.semilogx(freq[1:], db[1:], lw=0.7, color="#2ca02c")
        for tone in tones:
            ax.axvline(tone, color="#d62728", ls="--", lw=0.8, alpha=0.7)
        for f, level in detected:
            ax.plot(f, level, "v", color="#d62728", ms=6)
        ax.set_xlim(100, rate / 2)
        ax.set_ylim(-90, 5)
        ax.grid(which="both", alpha=0.3)
        ax.set_ylabel("dB rel. peak")
        if row == 0:
            ax.set_title("FFT magnitude (Hann window)", fontsize=10)
        if row == 2:
            ax.set_xlabel("frequency (Hz)")
        ax.text(0.02, 0.04, tone_text, transform=ax.transAxes, fontsize=8, color="#d62728")

        ax = axes[row][2]
        ax.semilogx(psd_f[1:], psd_db[1:], lw=0.8, color="#9467bd")
        for tone in tones:
            ax.axvline(tone, color="#d62728", ls="--", lw=0.8, alpha=0.7)
        ax.set_xlim(100, rate / 2)
        ax.set_ylim(-90, 5)
        ax.grid(which="both", alpha=0.3)
        ax.set_ylabel("dB rel. peak")
        if row == 0:
            ax.set_title("PSD (Welch, 2048-point segments)", fontsize=10)
        if row == 2:
            ax.set_xlabel("frequency (Hz)")

    fig.text(
        0.01,
        0.005,
        "Superimposed tones come from a custom 1024-point wavetable holding one period of "
        "the tones' greatest common divisor. Dashed red lines mark the intended "
        "frequencies; triangles mark detected peaks. Amplitudes are raw counts - Phase 3 "
        "does not convert to volts.",
        fontsize=7.5,
        color="#555555",
    )
    fig.tight_layout(rect=(0, 0.02, 1, 0.96))
    fig.savefig(args.output, dpi=130)
    print(f"written to {args.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
