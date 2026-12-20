#!/usr/bin/env python3
"""Probe whether a timed-out AnalogShot capture keeps its pre-trigger rate.

Throwaway bench tooling. An untriggered LogicShot capture stays at its
pre-trigger rate for the whole buffer (ARCHITECTURE, "Logic capture,
measured"). ``Scope`` gives every AnalogShot capture a piecewise time axis
whatever its cause; if AnalogShot behaves like LogicShot, that axis is wrong
for captures ending ``Auto``.

**Bench setup.** The generator on channel A (directly or through 1 kohm).
Anything else may stay connected.

For each rate, one capture triggered at mid-window and one with the trigger
level above the signal so it cannot fire. Each record's rate is measured from
the generator's known period separately before and after the planned trigger
index. Raw counts are kept in the evidence file (JOURNAL C-44).
"""

from __future__ import annotations

import argparse
import datetime
import json
import sys
from pathlib import Path

import numpy as np
from _port import add_port_arguments, resolve_port

from bitscope import Scope
from bitscope.generator import Waveform

EVIDENCE = Path(__file__).resolve().parent.parent / "bench" / "evidence"


def rising_crossings(counts: np.ndarray) -> np.ndarray:
    """Return fractional indices where ``counts`` rises through its midpoint."""
    x = counts.astype(float)
    mid = (x.max() + x.min()) / 2
    below = x < mid
    idx = np.flatnonzero(below[:-1] & ~below[1:])
    # Linear interpolation between the two samples straddling the midpoint.
    return idx + (mid - x[idx]) / (x[idx + 1] - x[idx])


def region_rate(crossings: np.ndarray, lo: float, hi: float, awg_hz: float):
    """Sample rate from whole periods whose crossings lie in ``[lo, hi)``."""
    c = crossings[(crossings >= lo) & (crossings < hi)]
    if c.size < 3:
        return None, int(max(c.size - 1, 0))
    periods = c.size - 1
    return (c[-1] - c[0]) / periods * awg_hz, periods


def main(argv=None):
    """Capture triggered and untriggered AnalogShot records; keep raw counts."""
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    add_port_arguments(ap)
    ap.add_argument("--awg-hz", type=float, default=50_000.0)
    ap.add_argument("--samples", type=int, default=4000)
    args = ap.parse_args(argv)

    scope = Scope(resolve_port(ap, args))
    started = datetime.datetime.now()
    log = {
        "probe": "shot_timeout",
        "started": started.isoformat(timespec="seconds"),
        "serial": scope.serial,
        "args": vars(args),
        "captures": [],
    }
    try:
        plan = scope.generate(args.awg_hz, Waveform.SINE, 0.0, 3.3, min_samples=8)
        awg = plan.actual_frequency_hz
        log["awg_hz"] = awg
        print(f"unit {scope.unit_label}; generator sine {awg:.3f} Hz on A")

        check = scope.capture(("A",), duration_s=1e-3, samples=1000, volts=(-0.5, 4.0))
        pp = float(check["A"].peak_to_peak_v)
        print(f"channel A peak-to-peak {pp:.2f} V")
        if pp < 1.0:
            print("REFUSING: no generator signal on channel A; wire AWG to CHA.")
            log["refused"] = f"channel A peak-to-peak {pp:.3f} V"
            return 1

        print(
            "\n  rate MSa/s  trigger  cause  mode           pre-trig Sa/s (n)"
            "      post-trig Sa/s (n)"
        )
        for rate in (8e6, 10e6, 20e6):
            duration = args.samples / rate
            for label, level in (("mid", None), ("never", 50.0)):
                ts = scope.capture(
                    ("A",),
                    duration_s=duration,
                    samples=args.samples,
                    volts=(-0.5, 4.0),
                    trigger_level_v=level,
                    timeout_s=0.05,
                )
                tr = ts["A"]
                counts = np.asarray(tr.counts)
                c = rising_crossings(counts)
                # An untriggered record has no trigger index (time_axis then
                # spaces it uniformly at the requested rate); split it where
                # the trigger would have sat, at the default position 0.25.
                split = tr.trigger_index
                if split is None:
                    split = len(counts) // 4
                pre, npre = region_rate(c, 0, split, awg)
                post, npost = region_rate(c, split, len(counts), awg)
                whole, nwhole = region_rate(c, 0, len(counts), awg)
                fmt = lambda r: f"{r:14.0f}" if r else "           ---"  # noqa: E731
                print(
                    f"  {rate / 1e6:9.0f}  {label:7s}  {tr.cause.name:5s}  "
                    f"{tr.sample_rate_hz:11.0f}/{tr.pre_trigger_sample_rate_hz or 0:9.0f}"
                    f"  {fmt(pre)} ({npre:2d})  {fmt(post)} ({npost:2d})"
                    f"  whole {fmt(whole)} ({nwhole:2d})"
                )
                log["captures"].append(
                    {
                        "requested_rate_sa_per_s": rate,
                        "trigger": label,
                        "cause": tr.cause.name,
                        "reported_rate_sa_per_s": tr.sample_rate_hz,
                        "reported_pre_trigger_rate_sa_per_s": tr.pre_trigger_sample_rate_hz,
                        "trigger_index": tr.trigger_index,
                        "measured_pre_sa_per_s": pre,
                        "measured_post_sa_per_s": post,
                        "measured_whole_sa_per_s": whole,
                        "split_index": split,
                        "counts": counts.tolist(),
                    }
                )
    finally:
        try:
            scope.stop_generator()
        finally:
            scope.close()
            EVIDENCE.mkdir(exist_ok=True)
            out = EVIDENCE / f"shot_timeout_{started.strftime('%Y-%m-%dT%H%M%S')}.json"
            with out.open("x") as fh:
                fh.write(json.dumps(log) + "\n")
            print(f"\nwrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
