# Reconstructed 2026-11-14 from ARCHITECTURE 'Primary clock, measured'; the original was never committed.  # noqa: E501
"""Transfer the host's NTP-disciplined clock onto the Arduino reference clock.

The Uno prints ``MARK <seq>`` every 20 000 Timer1 compares. Each compare
toggles D9, so one mark is 20 000 toggles = 10 000 D9 cycles, nominally 1 s.
Each mark is timestamped at receipt with both ``time.time()`` (NTP-disciplined;
the reference) and ``time.monotonic()`` (``mach_absolute_time()`` on macOS, no
NTP correction; reported only to show the disagreement, JOURNAL C-21).

Usage::

    python3 bench/clock_transfer.py --port /dev/cu.usbmodem1101
"""

import argparse
import datetime
import itertools
import json
import re
import sys
import time
from pathlib import Path

import numpy as np

BANNER = "BITSCOPE-REFCLK v1"
NOMINAL_D9_HZ = 10_000.0
_MARK = re.compile(r"^MARK (\d+)$")


def parse_marks(lines):
    """Extract sequence numbers from serial lines.

    Parameters
    ----------
    lines : iterable of str
        Raw lines; anything not of the form ``MARK <n>`` is ignored.

    Returns
    -------
    list of int
        Sequence numbers in order of appearance.
    """
    out = []
    for line in lines:
        m = _MARK.match(line.strip())
        if m:
            out.append(int(m.group(1)))
    return out


def detect_reset(seqs, banners):
    """Report whether the Uno reset during the run.

    Parameters
    ----------
    seqs : sequence of int
        Mark sequence numbers received, in order.
    banners : int
        Number of boot banners seen. More than one means a reboot.

    Returns
    -------
    bool
        True on a second banner or any step in ``seqs`` other than +1.
    """
    if banners > 1:
        return True
    return any(b - a != 1 for a, b in itertools.pairwise(seqs))


def fit_rate(t_s, seq, toggles_per_mark=20_000):
    """Fit the D9 frequency from mark arrival times.

    A mark is ``toggles_per_mark`` OC1A toggles, i.e. half that many D9
    cycles, so ``d9_hz = toggles_per_mark / 2 / mark_period_s``.

    Parameters
    ----------
    t_s : array_like
        Host receipt time of each mark, seconds (any epoch).
    seq : array_like
        Mark sequence numbers.
    toggles_per_mark : int, optional
        OC1A toggles (= timer compares) per mark.

    Returns
    -------
    d9_hz : float
        Fitted D9 frequency, Hz.
    ppm_error : float
        Deviation from the nominal 10 kHz, parts per million.
    residual_rms_s : float
        RMS of the time residuals about the fitted line, seconds.
    """
    t = np.asarray(t_s, dtype=float)
    s = np.asarray(seq, dtype=float)
    period_s, intercept_s = np.polyfit(s, t, 1)
    d9_hz = toggles_per_mark / 2.0 / period_s
    resid = t - (period_s * s + intercept_s)
    rms = float(np.sqrt(np.mean(resid**2)))
    return float(d9_hz), float((d9_hz / NOMINAL_D9_HZ - 1.0) * 1e6), rms


def _collect(port, duration_s):
    import serial  # deferred: only the bench run needs it

    seqs, t_wall, t_mono, banners = [], [], [], 0
    with serial.Serial(port, 115200, timeout=2.0) as ser:
        ser.reset_input_buffer()
        deadline = time.monotonic() + duration_s
        while time.monotonic() < deadline:
            raw = ser.readline()
            tw, tm = time.time(), time.monotonic()
            line = raw.decode("ascii", "replace").strip()
            if line == BANNER:
                banners += 1
            else:
                for n in parse_marks([line]):
                    seqs.append(n)
                    t_wall.append(tw)
                    t_mono.append(tm)
            if detect_reset(seqs, banners if banners else 1):
                raise RuntimeError(f"reference clock reset (seq {seqs[-3:]})")
    return seqs, t_wall, t_mono


def main(argv=None):
    """Run the transfer and write ``bench/evidence/clock_transfer_<date>.json``."""
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--port", required=True, help="the Uno's serial port")
    ap.add_argument("--duration-s", type=float, default=300.0)
    args = ap.parse_args(argv)

    seqs, t_wall, t_mono = _collect(args.port, args.duration_s)
    if len(seqs) < 3:
        print("too few marks to fit", file=sys.stderr)
        return 1
    d9_w, ppm_w, rms_w = fit_rate(t_wall, seqs)
    d9_m, ppm_m, rms_m = fit_rate(t_mono, seqs)
    record = {
        "date": datetime.date.today().isoformat(),
        "port": args.port,
        "duration_s": args.duration_s,
        "marks": len(seqs),
        "reference": "time.time()",
        "time_time": {"d9_hz": d9_w, "ppm_error": ppm_w, "residual_rms_s": rms_w},
        "monotonic": {"d9_hz": d9_m, "ppm_error": ppm_m, "residual_rms_s": rms_m},
        "clock_disagreement_ppm": ppm_m - ppm_w,
    }
    out = Path(__file__).parent / "evidence" / f"clock_transfer_{record['date']}.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(record, indent=2) + "\n")
    print(json.dumps(record, indent=2))
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
