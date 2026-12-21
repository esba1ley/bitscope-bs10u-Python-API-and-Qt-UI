#!/usr/bin/env python3
"""Shoot the logic-capture, UART and mixed-capture figures for the docs.

Photographs of a running instrument, like ``plot_analysis.py``: nothing tests
them, so re-run this whenever what they show changes. Needs the mixed bench
(``docs/bench.rst``), which is the logic and UART benches plus two wires: the
generator directly to CHA and through 1 kohm to D0, +3.3 V through 1 kohm to
D1 and D6, and an Uno running ``bench/arduino/uart_burst`` with its TX through
separate 1 kohm resistors to D4 and CHB.

Every mark on a figure --- the trigger edge, the rate switch, frame starts ---
comes from the trace's or the frames' own fields. The one exception is the
UART zoom's bit-centre dots: the decoder does not return them, so they are
drawn by its documented rule, ``start_s + (k + 0.5) / baud``.

    python3 spike/plot_logic_figures.py --serial <serial> --uno <port>
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from _port import add_port_arguments, resolve_port

from bitscope import Scope, decode_uart
from bitscope.generator import Waveform

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "bench"))
from uart_burst import UartBurst  # noqa: E402

STATIC = ROOT / "docs" / "_static"
INK, INK2, GRID = "#191919", "#666666", "#e7e7e7"
TRACE = "#257de0"
PRE_SHADE, POST_SHADE = "#f4f4f4", "#eaf2fc"
MARK = "#b2182b"


def _style():
    plt.rcParams.update(
        {
            "font.size": 9,
            "text.color": INK,
            "axes.labelcolor": INK2,
            "axes.edgecolor": "#c2c2c2",
            "xtick.color": INK2,
            "ytick.color": INK2,
            "svg.hashsalt": "bitscope",
        }
    )


def _lanes(ax, trace, pins, t_scale=1e6):
    """Draw stepped logic lanes, first pin on top; return the lane y offsets."""
    t = trace.seconds * t_scale
    offsets = {}
    for i, pin in enumerate(pins):
        y0 = len(pins) - 1 - i
        offsets[pin] = y0
        if i % 2 == 0:
            ax.axhspan(y0 - 0.2, y0 + 0.8, color="#fafafa", lw=0, zorder=0)
        ax.step(t, y0 + 0.6 * trace.pin(pin), where="post", color=TRACE, lw=1.6)
    ax.set_yticks([offsets[p] + 0.3 for p in pins], [f"{p}  (D{p[1:]})" for p in pins])
    ax.tick_params(left=False)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    return offsets


def figure_timing(scope, out):
    """LogicShot at 40 MSa/s: the trigger edge, the rate switch, both regions."""
    plan = scope.generate(50_000.0, Waveform.SQUARE, 0.0, 3.3, min_samples=8)
    try:
        trace = scope.capture_logic(
            trigger="L0",
            duration_s=4000 / 40e6,
            samples=4000,
            trigger_position=0.5,
            timeout_s=0.2,
        )
    finally:
        scope.stop_generator()
    assert trace.triggered and trace.rate_switch_index is not None, trace.cause
    pins = [f"L{k}" for k in range(8)]
    t_us = trace.seconds * 1e6
    switch_us = t_us[trace.rate_switch_index]

    fig, (ax, zoom) = plt.subplots(
        2, 1, figsize=(10, 7.2), gridspec_kw={"height_ratios": [2.2, 1]}, layout="constrained"
    )
    ax.axvspan(t_us[0], switch_us, color=PRE_SHADE, zorder=0)
    ax.axvspan(switch_us, t_us[-1], color=POST_SHADE, zorder=0)
    _lanes(ax, trace, pins)
    ax.axvline(0, color=MARK, lw=1.2)
    ax.text(0, 8.05, " trigger: L0 rising (t = 0)", color=MARK, fontsize=8.5, va="bottom")
    pre = trace.pre_trigger_sample_rate_hz / 1e6
    post = trace.sample_rate_hz / 1e6
    ax.text(t_us[0] + 3, -0.75, f"before the switch: {pre:.0f} MSa/s", color=INK2, fontsize=8.5)
    ax.text(switch_us + 1, -0.75, f"after: {post:.0f} MSa/s", color=INK2, fontsize=8.5)
    ax.set_ylim(-0.95, 8.4)
    ax.set_xlim(t_us[0], t_us[-1])
    ax.set_xlabel("time from trigger (µs)")
    ax.set_title(
        f"LogicShot capture: generator {plan.actual_frequency_hz / 1e3:.0f} kHz square on D0, "
        "+3.3 V on D1 and D6, Uno TX idling high on D4",
        loc="left",
        fontsize=10,
    )

    lo, hi = trace.trigger_index - 6, trace.rate_switch_index + 12
    window = slice(lo, hi)
    zoom.step(t_us[window], trace.pin("L0")[window], where="post", color=TRACE, lw=1.6)
    zoom.plot(t_us[window], trace.pin("L0")[window], "o", color=TRACE, ms=4)
    zoom.axvline(0, color=MARK, lw=1.2)
    zoom.axvline(switch_us, color=INK2, lw=1, ls="--")
    zoom.text(0, 1.12, " edge (trigger_index)", color=MARK, fontsize=8.5)
    zoom.text(switch_us, 1.12, " rate switch (rate_switch_index)", color=INK2, fontsize=8.5)
    zoom.set_ylim(-0.25, 1.35)
    zoom.set_yticks([0, 1], ["0", "1"])
    zoom.set_xlabel("time from trigger (µs) --- each dot is one sample of L0")
    zoom.set_title(
        "Around the trigger: the edge within one sample of trigger_index; "
        "the slow rate continues until rate_switch_index",
        loc="left",
        fontsize=9.5,
    )
    for side in ("top", "right"):
        zoom.spines[side].set_visible(False)
    zoom.grid(axis="x", color=GRID, lw=0.6)
    fig.savefig(out, dpi=130)
    plt.close(fig)


def figure_idle(scope, out):
    """Show the idle qualifier on a ~100 us low half-period: 50 us fires, 150 us never."""
    plan = scope.generate(5_000.0, Waveform.SQUARE, 0.0, 3.3, min_samples=8)
    try:
        traces = [
            scope.capture_logic(
                trigger="L0",
                trigger_idle_s=idle,
                duration_s=1e-3,
                samples=1000,
                trigger_position=0.4,
                timeout_s=0.1,
            )
            for idle in (50e-6, 150e-6)
        ]
    finally:
        scope.stop_generator()

    fig, axes = plt.subplots(2, 1, figsize=(10, 4.6), sharex=False, layout="constrained")
    for ax, trace, idle_us in zip(axes, traces, (50, 150), strict=True):
        t = trace.seconds * 1e6
        ax.step(t, trace.pin("L0"), where="post", color=TRACE, lw=1.6)
        ax.set_ylim(-0.3, 1.45)
        ax.set_yticks([0, 1], ["0", "1"])
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)
        if trace.triggered:
            ax.axvspan(-idle_us, 0, color=POST_SHADE, zorder=0)
            ax.axvline(0, color=MARK, lw=1.2)
            ax.text(
                -idle_us,
                1.18,
                f" L0 low for at least {idle_us} µs, then rising: triggered at t = 0",
                fontsize=8.5,
                color=INK,
            )
            ax.set_xlabel("time from trigger (µs)")
        else:
            ax.text(
                t[0],
                1.18,
                f" trigger_idle_s = {idle_us} µs: L0 is never low that long, so no edge "
                f"qualifies; the capture ended on its timeout ({trace.cause.name})",
                fontsize=8.5,
                color=INK,
            )
            ax.set_xlabel("time from start of record (µs) --- no trigger")
        ax.set_title(f"trigger_idle_s = {idle_us} µs", loc="left", fontsize=10)
    fig.suptitle(
        f"The idle qualifier: L0 is a {plan.actual_frequency_hz / 1e3:.0f} kHz square, "
        "low for about 100 µs each period",
        x=0.01,
        ha="left",
        fontsize=10.5,
    )
    fig.savefig(out, dpi=130)
    plt.close(fig)


def figure_uart(scope, uno, out, baud=115200):
    """Show an Uno burst on L4 decoded: each frame's byte, and one frame's bits."""
    first, count = 0x41, 5
    uno.send(baud, "8N1", first, count, delay_ms=150)
    trace = scope.capture_logic(
        trigger="L4",
        trigger_falling=True,
        trigger_idle_s=2 * 10 / baud,
        trigger_position=0.02,
        duration_s=12000 / (10 * baud),
        samples=12000,
        timeout_s=0.25,
    )
    uno.wait_done()
    frames = decode_uart(trace, "L4", baud)[:count]
    assert bytes(f.value for f in frames) == bytes(range(first, first + count)), frames

    t_us = trace.seconds * 1e6
    line = trace.pin("L4")
    span = slice(None, int(np.searchsorted(trace.seconds, frames[-1].end_s + 30e-6)))
    fig, (ax, zoom) = plt.subplots(2, 1, figsize=(10, 5.6), layout="constrained")
    ax.step(t_us[span], line[span], where="post", color=TRACE, lw=1.4)
    for k, frame in enumerate(frames):
        s, e = frame.start_s * 1e6, frame.end_s * 1e6
        ax.axvspan(s, e, color=POST_SHADE if k % 2 == 0 else PRE_SHADE, zorder=0)
        ax.text((s + e) / 2, 1.2, f"{chr(frame.value)!r}  0x{frame.value:02x}", ha="center")
        ax.text((s + e) / 2, -0.42, f"{s:.1f} µs", ha="center", fontsize=7.5, color=INK2)
    ax.set_ylim(-0.6, 1.45)
    ax.set_yticks([0, 1], ["0", "1"])
    ax.set_xlabel("time from trigger (µs) --- shaded: one frame each; below: start_s")
    ax.set_title(
        f"An Uno sends 'ABCDE' at {baud} baud, 8N1, on D4 (L4); decode_uart returns "
        "each byte with its start time",
        loc="left",
        fontsize=10,
    )

    frame = frames[0]
    bit_s = 1 / baud
    lo = int(np.searchsorted(trace.seconds, frame.start_s - 1.0 * bit_s))
    hi = int(np.searchsorted(trace.seconds, frame.end_s + 1.0 * bit_s))
    zoom.step(t_us[lo:hi], line[lo:hi], where="post", color=TRACE, lw=1.6)
    names = ["start", *(f"b{k}" for k in range(8)), "stop"]
    for k, name in enumerate(names):
        a = (frame.start_s + k * bit_s) * 1e6
        zoom.axvspan(a, a + bit_s * 1e6, color=PRE_SHADE if k % 2 else "#ffffff", zorder=0)
        centre = frame.start_s + (k + 0.5) * bit_s
        i = int(np.argmin(np.abs(trace.seconds - centre)))
        zoom.plot(centre * 1e6, line[i], "o", color=MARK, ms=5, zorder=3)
        zoom.text(a + bit_s * 0.5e6, 1.2, name, ha="center", fontsize=8)
        zoom.text(a + bit_s * 0.5e6, -0.42, str(int(line[i])), ha="center", fontsize=8.5)
    zoom.set_ylim(-0.6, 1.45)
    zoom.set_yticks([0, 1], ["0", "1"])
    zoom.set_xlabel(
        "time from trigger (µs) --- red dots: where each bit is read, its centre; "
        "data bits are least significant first"
    )
    zoom.set_title(
        f"The first frame: 0x{frame.value:02x} = {frame.value:08b}b, read bit 0 first",
        loc="left",
        fontsize=9.5,
    )
    for a in (ax, zoom):
        for side in ("top", "right"):
            a.spines[side].set_visible(False)
    fig.savefig(out, dpi=130)
    plt.close(fig)


def figure_mixed(scope, uno, out, baud=115200):
    """Show CHA, CHB and logic on one axis, triggered on CHB, and one edge zoomed."""
    plan = scope.generate(5_000.0, Waveform.SQUARE, 0.0, 3.3, min_samples=8)
    try:
        uno.send(baud, "8N1", 0x20, 64, delay_ms=150)
        trace = scope.capture_mixed(
            channels=("A", "B"),
            duration_s=6000 * 15 / 40e6,
            samples=6000,
            trigger="B",
            trigger_falling=True,
            trigger_level_v=2.5,
            trigger_position=0.1,
            timeout_s=0.25,
        )
        uno.wait_done()
    finally:
        scope.stop_generator()

    fig = plt.figure(figsize=(10, 7.4), layout="constrained")
    grid = fig.add_gridspec(4, 1, height_ratios=[1, 1, 1.6, 1.4])
    cha = fig.add_subplot(grid[0])
    chb = fig.add_subplot(grid[1], sharex=cha)
    lanes = fig.add_subplot(grid[2], sharex=cha)
    zoom = fig.add_subplot(grid[3])
    for ax, name, label in (
        (cha, "A", f"CHA: generator, {plan.actual_frequency_hz / 1e3:.0f} kHz square"),
        (chb, "B", "CHB: Uno TX, 115200 baud"),
    ):
        analog = trace.analog[name]
        ax.plot(analog.seconds * 1e6, analog.volts, color=TRACE, lw=1.1)
        ax.set_ylabel("V")
        ax.set_title(label, loc="left", fontsize=9.5)
        ax.axvline(0, color=MARK, lw=1.1)
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)
        ax.tick_params(labelbottom=False)
    # An analog trigger records the comparators in place of L6 and L7.
    _lanes(lanes, trace.logic, ["L0", "L1", "L4"])
    lanes.axvline(0, color=MARK, lw=1.1)
    lanes.set_xlabel("time from trigger (µs), one axis for all three")
    lanes.set_title(
        "Logic: L0 is the generator through 1 kΩ, L4 the Uno's TX, L1 tied high "
        "(an analog trigger leaves L6 and L7 uncaptured)",
        loc="left",
        fontsize=9.5,
    )

    # Zoom on the trigger edge: CHB's samples and L4's on the shared axis.
    analog, logic = trace.analog["B"], trace.logic
    window_us = 12
    a = np.abs(analog.seconds * 1e6) <= window_us
    lg = np.abs(logic.seconds * 1e6) <= window_us
    zoom.plot(analog.seconds[a] * 1e6, analog.volts[a], "o-", color=TRACE, ms=3.5, lw=1)
    zoom.step(
        logic.seconds[lg] * 1e6,
        5.0 * logic.pin("L4")[lg],
        where="post",
        color=INK2,
        lw=1.2,
        ls="--",
    )
    zoom.axvline(0, color=MARK, lw=1.1)
    zoom.text(0, 5.4, " trigger: CHB falling through 2.5 V", color=MARK, fontsize=8.5)
    zoom.set_ylim(-0.6, 6.0)
    zoom.set_ylabel("V")
    zoom.set_xlabel(
        "time from trigger (µs): dots are CHB samples; dashed is L4 (scaled to 5 V)"
    )
    zoom.set_title(
        f"The start bit seen by both: CHB at {analog.sample_rate_hz / 1e6:.2f} MSa/s, "
        f"L4 at {logic.sample_rate_hz / 1e6:.2f} MSa/s, aligned by the driver",
        loc="left",
        fontsize=9.5,
    )
    for side in ("top", "right"):
        zoom.spines[side].set_visible(False)
    zoom.grid(axis="x", color=GRID, lw=0.6)
    fig.savefig(out, dpi=130)
    plt.close(fig)


def main(argv=None):
    """Shoot all four figures into docs/_static."""
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    add_port_arguments(ap)
    ap.add_argument("--uno", required=True, help="the UART fixture Uno's port")
    ap.add_argument("--outdir", type=Path, default=STATIC)
    args = ap.parse_args(argv)
    _style()
    scope = Scope(resolve_port(ap, args))
    uno = UartBurst(args.uno)
    try:
        figure_timing(scope, args.outdir / "logic_timing.png")
        figure_idle(scope, args.outdir / "logic_idle.png")
        figure_uart(scope, uno, args.outdir / "uart_decode.png")
        figure_mixed(scope, uno, args.outdir / "mixed_capture.png")
    finally:
        uno.close()
        scope.close()
    for name in ("logic_timing", "logic_idle", "uart_decode", "mixed_capture"):
        print(args.outdir / f"{name}.png")
    return 0


if __name__ == "__main__":
    sys.exit(main())
