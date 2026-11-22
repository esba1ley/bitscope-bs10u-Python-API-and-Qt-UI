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
from typing import NamedTuple

import numpy as np

BANNER = "BITSCOPE-REFCLK v1"
NOMINAL_D9_HZ = 10_000.0
_MARK = re.compile(r"^MARK (\d+)$")
#: Longest gap between marks before the run is abandoned; marks are ~1 s apart.
STALL_S = 3.0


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


class RateFit(NamedTuple):
    """The D9 frequency fitted from a mark stream, with its uncertainty.

    Attributes
    ----------
    d9_hz : float
        Fitted D9 frequency, Hz.
    ppm_error : float
        Deviation from the nominal 10 kHz, parts per million.
    residual_rms_s : float
        RMS of the time residuals about the fitted line, seconds.
    d9_hz_sigma : float
        Standard error of ``d9_hz``, Hz, propagated from the slope's.
    ppm_sigma : float
        Standard error of ``ppm_error``, parts per million.
    """

    d9_hz: float
    ppm_error: float
    residual_rms_s: float
    d9_hz_sigma: float
    ppm_sigma: float


def fit_rate(t_s, seq, toggles_per_mark=20_000):
    """Fit the D9 frequency from mark arrival times.

    A mark is ``toggles_per_mark`` OC1A toggles, i.e. half that many D9
    cycles, so ``d9_hz = toggles_per_mark / 2 / mark_period_s``.

    The mark period is the slope of an ordinary least-squares line through
    ``(seq, t_s)``. Its standard error is ``sqrt(SSR / (n - 2) / Sxx)``, and
    because ``d9_hz`` is inversely proportional to the period, its relative
    standard error is the slope's. It describes the scatter of receipt times
    about the line only: it carries nothing of a bias in the reference clock.

    Parameters
    ----------
    t_s : array_like
        Host receipt time of each mark, seconds (any epoch).
    seq : array_like
        Mark sequence numbers; at least three.
    toggles_per_mark : int, optional
        OC1A toggles (= timer compares) per mark.

    Returns
    -------
    RateFit
        The first three fields are ``(d9_hz, ppm_error, residual_rms_s)``, in
        the order this function has always returned them.

    Raises
    ------
    ValueError
        With fewer than three marks, when no standard error exists.
    """
    t = np.asarray(t_s, dtype=float)
    s = np.asarray(seq, dtype=float)
    if t.size < 3:
        raise ValueError(f"need at least 3 marks to fit a rate with an error; got {t.size}")
    period_s, intercept_s = np.polyfit(s, t, 1)
    d9_hz = toggles_per_mark / 2.0 / period_s
    resid = t - (period_s * s + intercept_s)
    rms = float(np.sqrt(np.mean(resid**2)))
    sxx = float(np.sum((s - s.mean()) ** 2))
    period_sigma_s = float(np.sqrt(np.sum(resid**2) / (t.size - 2) / sxx))
    d9_sigma = abs(d9_hz) * period_sigma_s / abs(period_s)
    return RateFit(
        float(d9_hz),
        float((d9_hz / NOMINAL_D9_HZ - 1.0) * 1e6),
        rms,
        float(d9_sigma),
        float(d9_sigma / NOMINAL_D9_HZ * 1e6),
    )


def stalled(now_s, last_mark_s, limit_s=STALL_S):
    """Report whether the mark stream has gone quiet for too long.

    Parameters
    ----------
    now_s, last_mark_s : float
        The current time and the receipt time of the last mark (or the start
        of collection, before the first), on the same monotonic clock.
    limit_s : float, optional
        Longest tolerated gap. Marks are nominally 1 s apart.

    Returns
    -------
    bool
        True once more than ``limit_s`` has passed without a mark.
    """
    return now_s - last_mark_s > limit_s


_SNTP = re.compile(r"^([+-]?\d+\.\d+) \+/- (\d+\.\d+) ")


def parse_sntp(line):
    """Return the offset and its stated error from one line of ``sntp`` output.

    ``sntp <server>`` (macOS, no privileges, sets nothing) prints
    ``<offset> +/- <error> <server> <address>``. The offset is the server's
    time minus the host's ``time.time()``, in seconds.

    Parameters
    ----------
    line : str
        The last line of ``sntp`` output.

    Returns
    -------
    tuple of float
        ``(offset_s, error_s)``.

    Raises
    ------
    ValueError
        If the line is not an offset, e.g. a timeout message.
    """
    m = _SNTP.match(line.strip())
    if m is None:
        raise ValueError(f"not an sntp offset line: {line!r}")
    return float(m.group(1)), float(m.group(2))


class Bracket(NamedTuple):
    """Host clock rates measured against NTP across a run.

    Attributes
    ----------
    baseline_s : float
        True time between the mean query before and the mean query after.
    monotonic_ppm, time_ppm : float
        Rate error of ``time.monotonic()`` and of ``time.time()`` against NTP
        over the baseline; positive runs fast.
    sigma_ppm : float
        Standard error of either rate, from the queries' stated errors.
    """

    baseline_s: float
    monotonic_ppm: float
    time_ppm: float
    sigma_ppm: float


def bracket_rate_error(before, after):
    """Measure both host clocks' rates against NTP queries either side of a run.

    True time at a query is ``t_time_s + offset_s``. Over the baseline between
    the two ends, a host clock's rate error is its elapsed time over the true
    elapsed time, minus one. Each end averages its queries; its error is the
    mean stated error over ``sqrt(n)``, and the two ends combine in quadrature.
    That treats the stated errors as independent; a path asymmetry constant
    across the run cancels in the difference and is not covered.

    Parameters
    ----------
    before, after : sequence of mapping
        Queries, each with ``t_time_s``, ``t_monotonic_s``, ``offset_s`` and
        ``error_s``.

    Returns
    -------
    Bracket
    """

    def end(queries):
        a = {k: np.array([q[k] for q in queries], dtype=float) for k in queries[0]}
        return (
            float(np.mean(a["t_time_s"] + a["offset_s"])),
            float(np.mean(a["t_time_s"])),
            float(np.mean(a["t_monotonic_s"])),
            float(np.mean(a["error_s"]) / np.sqrt(a["error_s"].size)),
        )

    true0, wall0, mono0, err0 = end(before)
    true1, wall1, mono1, err1 = end(after)
    baseline = true1 - true0
    return Bracket(
        baseline,
        ((mono1 - mono0) / baseline - 1.0) * 1e6,
        ((wall1 - wall0) / baseline - 1.0) * 1e6,
        float(np.hypot(err0, err1) / baseline * 1e6),
    )


def correct_frequency(hz, clock_ppm):
    """Correct a frequency fitted on a host clock with a known rate error.

    A clock running ``clock_ppm`` fast counts long intervals as longer, so a
    period fitted on it reads long and the frequency low: multiply back.

    Parameters
    ----------
    hz : float
        Frequency fitted on that clock.
    clock_ppm : float
        The clock's rate error, positive fast.

    Returns
    -------
    float
    """
    return hz * (1.0 + clock_ppm * 1e-6)


def _ntp_queries(server, n):
    import subprocess  # deferred: only the bench run needs it

    out = []
    for i in range(n):
        if i:
            time.sleep(2.0)
        tw, tm = time.time(), time.monotonic()
        res = subprocess.run(["sntp", server], capture_output=True, text=True, timeout=30)
        lines = (res.stdout + res.stderr).strip().splitlines()
        offset, error = parse_sntp(lines[-1] if lines else "")
        out.append({"t_time_s": tw, "t_monotonic_s": tm, "offset_s": offset, "error_s": error})
    return out


def evidence_path(directory, when):
    """Return the evidence file for a run started at ``when``.

    The name carries the time as well as the date, so a second run on the
    same day does not replace the first; :func:`main` also refuses to
    overwrite a file that exists.

    Parameters
    ----------
    directory : pathlib.Path
        Where evidence is kept.
    when : datetime.datetime
        The run's start time.

    Returns
    -------
    pathlib.Path
        ``<directory>/clock_transfer_<YYYY-MM-DDTHHMMSS>.json``.
    """
    return Path(directory) / f"clock_transfer_{when.strftime('%Y-%m-%dT%H%M%S')}.json"


def _collect(port, duration_s):
    import serial  # deferred: only the bench run needs it

    seqs, t_wall, t_mono, banners = [], [], [], 0
    # A short read timeout, so a silent Uno is noticed within the stall limit
    # rather than after one long blocking read.
    with serial.Serial(port, 115200, timeout=0.5) as ser:
        ser.reset_input_buffer()
        start = time.monotonic()
        deadline = start + duration_s
        last_mark = start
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
                    last_mark = tm
            if detect_reset(seqs, banners if banners else 1):
                raise RuntimeError(f"reference clock reset (seq {seqs[-3:]})")
            if stalled(tm, last_mark):
                raise RuntimeError(
                    f"no MARK for {tm - last_mark:.1f} s (limit {STALL_S:g} s); "
                    f"{len(seqs)} marks received. Is the Uno running the sketch?"
                )
    return seqs, t_wall, t_mono


def _now():
    return datetime.datetime.now()


def _fit_record(fit):
    return {
        "d9_hz": fit.d9_hz,
        "d9_hz_sigma": fit.d9_hz_sigma,
        "ppm_error": fit.ppm_error,
        "ppm_sigma": fit.ppm_sigma,
        "residual_rms_s": fit.residual_rms_s,
    }


def main(argv=None):
    """Run the transfer and write ``bench/evidence/clock_transfer_<timestamp>.json``."""
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--port", required=True, help="the Uno's serial port")
    ap.add_argument("--duration-s", type=float, default=300.0)
    ap.add_argument(
        "--reference",
        choices=("time", "monotonic"),
        default="time",
        help="which host clock is the reference; both are always fitted and recorded",
    )
    ap.add_argument(
        "--ntp-server",
        default=None,
        help="query this NTP server with sntp before and after, to measure both host clocks",
    )
    ap.add_argument("--ntp-queries", type=int, default=5, help="queries at each end")
    args = ap.parse_args(argv)

    started = _now()
    out = evidence_path(Path(__file__).parent / "evidence", started)
    if out.exists():
        print(f"refusing to overwrite {out}", file=sys.stderr)
        return 1
    import serial  # deferred: only the bench run needs it

    before = _ntp_queries(args.ntp_server, args.ntp_queries) if args.ntp_server else None
    try:
        seqs, t_wall, t_mono = _collect(args.port, args.duration_s)
    except serial.SerialException as exc:
        print(f"lost the Uno on {args.port}: {exc}; no evidence written", file=sys.stderr)
        return 1
    if len(seqs) < 3:
        print("too few marks to fit", file=sys.stderr)
        return 1
    wall = fit_rate(t_wall, seqs)
    mono = fit_rate(t_mono, seqs)
    after = _ntp_queries(args.ntp_server, args.ntp_queries) if args.ntp_server else None
    record = {
        "date": started.date().isoformat(),
        "started": started.isoformat(timespec="seconds"),
        "port": args.port,
        "requested_duration_s": args.duration_s,
        # What the fit actually spans, first mark to last, by the reference.
        "span_s": t_wall[-1] - t_wall[0],
        "marks": len(seqs),
        "reference": "time.monotonic()" if args.reference == "monotonic" else "time.time()",
        "time_time": _fit_record(wall),
        "monotonic": _fit_record(mono),
        "clock_disagreement_ppm": mono.ppm_error - wall.ppm_error,
        # Every mark, so the fit can be redone, plotted and its residuals read.
        "marks_raw": {
            "seq": [int(n) for n in seqs],
            "t_time_s": [float(t) for t in t_wall],
            "t_monotonic_s": [float(t) for t in t_mono],
        },
    }
    if before is not None:
        bracket = bracket_rate_error(before, after)
        record["ntp_bracket"] = {
            "server": args.ntp_server,
            **bracket._asdict(),
            "before": before,
            "after": after,
        }
        record["d9_hz_ntp_corrected"] = correct_frequency(mono.d9_hz, bracket.monotonic_ppm)
    out.parent.mkdir(exist_ok=True)
    with out.open("x") as fh:  # never replace earlier evidence
        fh.write(json.dumps(record, indent=2) + "\n")
    print(json.dumps({k: v for k, v in record.items() if k != "marks_raw"}, indent=2))
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
