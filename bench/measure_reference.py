"""Measure the reference clock's D9 with a BitScope, logging every capture.

The BitScope half of the primary-clock measurement (ARCHITECTURE, "Primary
clock, measured"). Each capture's D9 frequency is estimated by
:func:`~bitscope.analysis.estimate_frequency_crossings` on the unit's *stored*
clock; ``clock_transfer.py`` measures the same D9 against the host. The ratio
of the two corrects the stored clock (:func:`implied_clock_hz`). Run both over
the same minutes: the Uno's crystal drifts by ppm over tens of minutes.

Captures with no signal are logged and excluded, not dropped silently. They
are expected at the start: opening the Uno's port resets it, and D9 is quiet
for about a second and a half while the bootloader runs.

Usage::

    BITSCOPE_UNITS=bench/units.yaml python3 bench/measure_reference.py --serial <serial>
"""

import argparse
import datetime
import json
import sys
import time
from pathlib import Path

import numpy as np

#: Capture settings: 20 ms holds 200 cycles of a 10 kHz D9.
DURATION_S = 20e-3
SAMPLES = 4000


def has_signal(p2p_v, min_p2p_v=1.0):
    """Report whether a capture saw D9 at all.

    Parameters
    ----------
    p2p_v : float
        Peak-to-peak of the capture, volts.
    min_p2p_v : float, optional
        Smallest swing taken as a signal. D9 swings ~5 V; a quiet input reads
        tens of millivolts.

    Returns
    -------
    bool
    """
    return p2p_v >= min_p2p_v


def implied_clock_hz(stored_hz, reference_hz, measured_hz):
    """Return the primary clock implied by measuring a known frequency.

    A capture's time axis is built from the stored clock. If the true clock
    is ``c`` times the stored one, every frequency reads ``1/c`` times its
    true value, so ``c = reference / measured``.

    Parameters
    ----------
    stored_hz : float
        The clock the captures were taken with.
    reference_hz : float
        The source's true frequency, from the host-clock transfer.
    measured_hz : float
        The same source as the BitScope reported it.

    Returns
    -------
    float
    """
    return stored_hz * reference_hz / measured_hz


def block_means(t_s, f_hz, block_s=60.0):
    """Average readings over consecutive whole blocks of time.

    Parameters
    ----------
    t_s, f_hz : array_like
        Capture times and frequencies.
    block_s : float, optional
        Block length. A trailing partial block is discarded.

    Returns
    -------
    tuple of numpy.ndarray
        ``(centres_s, means_hz)``: each block's mean time and mean frequency.
    """
    t = np.asarray(t_s, dtype=float)
    f = np.asarray(f_hz, dtype=float)
    nblocks = int((t[-1] - t[0]) // block_s) if t.size else 0
    centres, means = [], []
    for k in range(nblocks):
        sel = (t >= t[0] + k * block_s) & (t < t[0] + (k + 1) * block_s)
        if sel.any():
            centres.append(t[sel].mean())
            means.append(f[sel].mean())
    return np.array(centres), np.array(means)


def summarise(t_s, f_hz, block_s=60.0):
    """Summarise a run of readings: mean, scatter, drift and their errors.

    Successive captures are not independent --- the source drifts --- so the
    per-capture standard error understates the uncertainty of the mean. The
    scatter of block means is the honest figure, and is what to quote.

    Parameters
    ----------
    t_s, f_hz : array_like
        Capture times and frequencies, signal-bearing captures only.
    block_s : float, optional
        Block length for the block standard error.

    Returns
    -------
    dict
        ``n``, ``mean_hz``, ``std_hz``, ``sem_hz``, ``blocks``,
        ``block_sem_hz`` (``None`` with fewer than two blocks), and
        ``drift_ppm`` (a fitted line's change across the run).
    """
    t = np.asarray(t_s, dtype=float)
    f = np.asarray(f_hz, dtype=float)
    std = float(f.std(ddof=1))
    _, means = block_means(t, f, block_s)
    slope = np.polyfit(t - t[0], f, 1)[0]
    return {
        "n": int(f.size),
        "mean_hz": float(f.mean()),
        "std_hz": std,
        "sem_hz": std / float(np.sqrt(f.size)),
        "blocks": int(means.size),
        "block_sem_hz": (
            float(means.std(ddof=1) / np.sqrt(means.size)) if means.size >= 2 else None
        ),
        "drift_ppm": float(slope * (t[-1] - t[0]) / f.mean() * 1e6),
    }


def main(argv=None):
    """Log D9 to ``bench/evidence/bitscope_reference_<timestamp>.json``."""
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("port", nargs="?", default=None, help="device node; omit to discover")
    ap.add_argument("--serial", default=None, help="choose the unit by its FTDI serial")
    ap.add_argument("--channel", default="A", choices=("A", "B"))
    ap.add_argument("--duration-s", type=float, default=1800.0)
    ap.add_argument("--min-p2p-v", type=float, default=1.0)
    args = ap.parse_args(argv)
    if args.port and args.serial:
        ap.error("a port and --serial both choose the unit; give one")

    from bitscope.analysis import estimate_frequency_crossings
    from bitscope.scope import Scope

    started = datetime.datetime.now()
    out = (
        Path(__file__).parent
        / "evidence"
        / (f"bitscope_reference_{started.strftime('%Y-%m-%dT%H%M%S')}.json")
    )
    rows = []
    with Scope(args.port, serial=args.serial) as scope:
        clock = scope.vm.model().constants["primary_clock_rate_hz"]
        deadline = time.monotonic() + args.duration_s
        while time.monotonic() < deadline:
            trace = scope.capture(
                channels=(args.channel,), duration_s=DURATION_S, samples=SAMPLES, timeout_s=0.05
            )[args.channel]
            tw, tm = time.time(), time.monotonic()
            p2p = float(np.ptp(trace.volts))
            hz = estimate_frequency_crossings(trace.volts, trace.sample_rate_hz)
            rows.append([tw, tm, float(hz), p2p, has_signal(p2p, args.min_p2p_v)])
        serial, label = scope.serial, scope.unit_label
    kept = [r for r in rows if r[4]]
    if len(kept) < 3:
        print(f"only {len(kept)} captures saw a signal; nothing to summarise", file=sys.stderr)
        return 1
    record = {
        "date": started.date().isoformat(),
        "started": started.isoformat(timespec="seconds"),
        "serial": serial,
        "label": label,
        "stored_clock_hz": clock.value,
        "stored_clock_provenance": clock.provenance.value,
        "channel": args.channel,
        "capture": {"duration_s": DURATION_S, "samples": SAMPLES},
        "min_p2p_v": args.min_p2p_v,
        "excluded_no_signal": len(rows) - len(kept),
        # monotonic time is the reference for summarising: it is never slewed.
        "summary": summarise([r[1] for r in kept], [r[2] for r in kept]),
        "columns": ["t_time_s", "t_monotonic_s", "d9_hz", "p2p_v", "has_signal"],
        "rows": rows,
    }
    out.parent.mkdir(exist_ok=True)
    with out.open("x") as fh:  # never replace earlier evidence
        fh.write(json.dumps(record) + "\n")
    print(json.dumps({k: v for k, v in record.items() if k != "rows"}, indent=2))
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
