#!/usr/bin/env python3
"""Generate the documentation figures for :mod:`bitscope.analysis`.

Uses real captures rather than synthetic data wherever the point is about the
instrument. Synthetic signals are only used where the point is about the maths
--- comparing a single periodogram against Welch averaging needs a known noise
floor to be a fair comparison.

Requires the generator jumpered to the channel under test.
"""

import argparse
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from bitscope import Scope
from bitscope.analysis import WaterfallBuffer, estimate_frequency, psd, spectrum
from bitscope.generator import sine_table

STATIC = "docs/_static"

WATERFALL_CAPTION = (
    "Each row is one capture's spectrum, colour is magnitude in dB relative to that\n"
    "capture's own peak. The fundamental tracks the generator; the fainter ridges running\n"
    "parallel above it are its harmonics, sweeping at 2x, 3x and so on. Nothing folds:\n"
    "Nyquist is 125 kHz here, so even the tenth harmonic of 12 kHz is still in band. The\n"
    "smear at bottom left is leakage from the generator's large DC term, which a 125 Hz\n"
    "bin cannot separate from a 400 Hz tone."
)

#: Dither applied to the generator, in both frequency and amplitude.
SPREAD = 0.05
#: Nominal wavetable amplitude as a fraction of full scale. Kept below one so
#: that the amplitude dither has room above it: asking for 1.05 x full scale
#: would clip at the DAC and quietly compress the spread being demonstrated.
HEADROOM = 0.9
NOMINAL_HZ = 1000.0
#: Low enough that one capture barely marks the canvas and only a path taken
#: repeatedly reaches full colour.
ALPHA = 0.06

PERSISTENCE_CAPTION = (
    "Every capture is drawn in full at low opacity, so brightness is the number of\n"
    "captures that took a path. The traces agree at the trigger and fan out with time\n"
    "from it, which is what a frequency error looks like: a phase error that accumulates.\n"
    "The amplitude dither shows up as a vertical spread that does not grow along the\n"
    "window. Lines rather than a 2D histogram keeps each capture continuous at any zoom."
)


def figure_spectra(scope, channel):
    """Amplitude spectrum against Welch PSD, on one real capture."""
    scope.generate(1000.0)
    try:
        trace = scope.capture(
            channels=(channel,), duration_s=40e-3, samples=6000, volts=(-1.0, 4.5)
        )[channel]
    finally:
        scope.stop_generator()

    rate = trace.sample_rate_hz
    freqs, db = spectrum(trace.volts, rate)
    pf, pdb = psd(trace.volts, rate, segment=1024)

    fig, axes = plt.subplots(1, 2, figsize=(13, 4.6), sharey=True)
    fig.suptitle(
        f"bitscope.analysis on a real capture - {len(trace)} samples at "
        f"{rate:,.0f} Sa/s, 1 kHz generator into CH{channel}",
        fontsize=11,
    )
    axes[0].semilogx(freqs[1:], db[1:], lw=0.7, color="#2ca02c")
    axes[0].set_title("spectrum() - single FFT, Hann window", loc="left", fontsize=10)
    axes[0].set_ylabel("dB relative to peak")
    axes[1].semilogx(pf[1:], pdb[1:], lw=1.0, color="#9467bd")
    axes[1].set_title("psd() - Welch, 1024-point segments", loc="left", fontsize=10)
    for ax in axes:
        ax.axvline(1000.0, color="#d62728", ls="--", lw=0.8, alpha=0.7)
        ax.set_xlabel("frequency (Hz)")
        ax.set_xlim(20, rate / 2)
        ax.set_ylim(-100, 5)
        ax.grid(which="both", alpha=0.3)
    fig.text(
        0.01,
        0.01,
        "The single FFT resolves each harmonic but its noise floor is ragged, varying tens\n"
        "of dB between adjacent bins. Welch averages that down to a floor you can read a\n"
        "number off, at the cost of resolution - which is why its higher harmonics merge\n"
        "into the skirt of the fundamental.",
        fontsize=7.5,
        color="#555555",
    )
    fig.tight_layout(rect=(0, 0.045, 1, 0.93))
    path = f"{STATIC}/analysis_spectra.png"
    fig.savefig(path, dpi=135)
    plt.close(fig)
    print(f"  wrote {path}")


def half_range(values):
    """Return half the peak-to-peak spread as a fraction of the mean.

    Quoted rather than a standard deviation so the number is directly
    comparable with the +/-5 % dither that produced it.
    """
    return float(np.ptp(values) / 2 / np.mean(values))


def figure_persistence(scope, channel, captures=120):
    """Overlay many captures to show a signal's run-to-run variability."""
    # A custom wavetable, rescaled per capture, is how the amplitude is varied:
    # the generator's output range is fixed, so the variation has to live in
    # the table itself.
    base = np.array(sine_table())
    rng = np.random.default_rng(20260913)
    traces, frequencies, amplitudes = [], [], []
    for _ in range(captures):
        gain = 1.0 + rng.uniform(-SPREAD, SPREAD)
        target = NOMINAL_HZ * (1.0 + rng.uniform(-SPREAD, SPREAD))
        table = 0.5 + (base - 0.5) * HEADROOM * gain
        scope.generate(target, waveform=table.tolist())
        try:
            trace = scope.capture(
                channels=(channel,), duration_s=3e-3, samples=1200, volts=(-1.0, 4.5)
            )[channel]
        finally:
            scope.stop_generator()
        traces.append(trace)
        frequencies.append(estimate_frequency(trace.volts, trace.sample_rate_hz))
        amplitudes.append(trace.peak_to_peak_v / 2)

    first = traces[0]
    width = min(len(t) for t in traces)
    stack = np.array([t.volts[:width] for t in traces])
    seconds = first.seconds[:width]

    # Zoom where the captures disagree most. With the frequency dithered, that
    # is late in the window: a phase error accumulates with time from trigger.
    deviation = stack.std(axis=0)
    worst = int(deviation.argmax())
    zoom = (seconds[worst] - 120e-6, seconds[worst] + 120e-6)

    fig, axes = plt.subplots(1, 3, figsize=(15, 4.9))
    fig.suptitle(
        f"Persistence display - {len(traces)} triggered captures, generator dithered "
        f"+/-{SPREAD:.0%} in both frequency and amplitude",
        fontsize=11,
    )

    axes[0].plot(seconds * 1e6, first.volts[:width], lw=0.9, color="#1f77b4")
    axes[0].axvspan(zoom[0] * 1e6, zoom[1] * 1e6, color="#d62728", alpha=0.16, lw=0)
    axes[0].set_title("one capture", loc="left", fontsize=10)
    axes[0].set_ylabel("volts (uncalibrated)")
    axes[0].grid(alpha=0.3)

    # Alpha low enough that a single trace is nearly invisible and only a path
    # taken repeatedly builds up to full colour. Lines rather than a histogram,
    # so each capture stays continuous however far the view is zoomed.
    for trace in traces:
        axes[1].plot(trace.seconds * 1e6, trace.volts, lw=0.8, alpha=ALPHA, color="#1f77b4")
        axes[2].plot(trace.seconds * 1e6, trace.volts, lw=0.8, alpha=ALPHA, color="#1f77b4")
    axes[1].set_title(f"all {len(traces)} overlaid", loc="left", fontsize=10)
    axes[1].axvspan(zoom[0] * 1e6, zoom[1] * 1e6, color="#d62728", alpha=0.16, lw=0)
    axes[2].set_title("the same overlay, zoomed", loc="left", fontsize=10)
    axes[2].set_xlim(zoom[0] * 1e6, zoom[1] * 1e6)
    inside = (seconds >= zoom[0]) & (seconds <= zoom[1])
    axes[2].set_ylim(stack[:, inside].min() - 0.05, stack[:, inside].max() + 0.05)

    measured = np.array([f for f in frequencies if f])
    axes[2].text(
        0.03,
        0.97,
        f"measured frequency {measured.mean():.0f} Hz "
        f"+/-{half_range(measured):.1%}\n"
        f"measured amplitude {np.mean(amplitudes):.3f} V "
        f"+/-{half_range(np.array(amplitudes)):.1%}\n"
        f"spread here {deviation[worst] * 1e3:.0f} mV",
        transform=axes[2].transAxes,
        fontsize=7.5,
        va="top",
        color="#333333",
        family="monospace",
        bbox={"facecolor": "white", "alpha": 0.75, "edgecolor": "none", "pad": 2.5},
    )

    for ax in axes:
        ax.set_xlabel("time from trigger (us)")
    for ax in axes[1:]:
        ax.grid(alpha=0.3)
    for ax in axes[:2]:
        ax.set_xlim(seconds[0] * 1e6, seconds[-1] * 1e6)

    fig.text(0.01, 0.01, PERSISTENCE_CAPTION, fontsize=7.5, color="#555555")
    fig.tight_layout(rect=(0, 0.125, 1, 0.93))
    path = f"{STATIC}/analysis_persistence.png"
    fig.savefig(path, dpi=135)
    plt.close(fig)
    print(f"  wrote {path}")


def figure_waterfall(scope, channel, steps=90):
    """Plot a spectrum evolving as the generator sweeps."""
    requested = np.geomspace(400.0, 12000.0, steps)
    buffer = None
    axis = None
    achieved = []
    for target in requested:
        plan = scope.generate(float(target), min_samples=20 if target > 8000 else 50)
        try:
            trace = scope.capture(
                channels=(channel,), duration_s=8e-3, samples=2000, volts=(-1.0, 4.5)
            )[channel]
        finally:
            scope.stop_generator()
        # The generator quantises; plot where the tone actually is, not where
        # it was asked to be.
        achieved.append(plan.actual_frequency_hz)
        freqs, db = spectrum(trace.volts, trace.sample_rate_hz)
        if buffer is None:
            buffer = WaterfallBuffer(depth=steps, bins=len(db))
            axis = freqs
        buffer.add(db)

    fig, ax = plt.subplots(figsize=(11, 5.2))
    # pcolormesh, not imshow: imshow spaces its columns uniformly between the
    # extents, so on a log axis the linear FFT bins would be drawn as though
    # they were log-spaced and the ridge would not sit at its own frequency.
    # The DC bin is dropped because a unipolar generator puts most of its
    # energy there and log(0) has nowhere to go.
    mesh = ax.pcolormesh(
        axis[1:],
        np.arange(buffer.rows),
        buffer.image[:, 1:],
        cmap="magma",
        vmin=-90,
        vmax=0,
        shading="auto",
        rasterized=True,
    )
    fig.colorbar(mesh, ax=ax, pad=0.01, label="dB relative to each capture's peak")
    ax.plot(
        achieved,
        np.arange(len(achieved)),
        color="#00d0ff",
        lw=0.9,
        ls="--",
        alpha=0.8,
        label="generator frequency (as achieved)",
    )
    ax.set_xscale("log")
    ax.set_xlim(200, axis[-1])
    ax.set_xlabel("frequency (Hz)")
    ax.set_ylabel("capture number (oldest at bottom)")
    ax.set_title(
        f"WaterfallBuffer - {buffer.rows} spectra as the generator sweeps 400 Hz to 12 kHz",
        fontsize=11,
    )
    ax.legend(loc="upper left", fontsize=8)
    fig.text(0.01, 0.01, WATERFALL_CAPTION, fontsize=7.5, color="#555555")
    fig.tight_layout(rect=(0, 0.06, 1, 1))
    path = f"{STATIC}/analysis_waterfall.png"
    fig.savefig(path, dpi=135)
    plt.close(fig)
    print(f"  wrote {path}")


def main(argv=None):
    """Generate every analysis figure."""
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("port", nargs="?", default=None)
    ap.add_argument("-c", "--channel", default="B", choices=("A", "B"))
    ap.add_argument("--only", choices=("spectra", "persistence", "waterfall"))
    args = ap.parse_args(argv)

    scope = Scope(args.port) if args.port else Scope.discover()
    try:
        print(f"{scope!r}")
        if args.only in (None, "spectra"):
            figure_spectra(scope, args.channel)
        if args.only in (None, "persistence"):
            figure_persistence(scope, args.channel)
        if args.only in (None, "waterfall"):
            figure_waterfall(scope, args.channel)
    finally:
        scope.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
