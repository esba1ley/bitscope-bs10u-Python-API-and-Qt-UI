r"""Plot a primary-clock measurement and print the numbers the docs quote.

Reads one run's evidence --- the host-clock transfer, the BitScope log taken
over the same minutes, and optionally the NTP bracket --- and writes three
figures:

``clock_transfer.png``
    Mark arrival against a nominal 1 s period on both host clocks, the
    residuals about each fit, and the NTP offsets either side of the run.
``clock_bitscope.png``
    The BitScope's D9 readings across the run, with one-minute block means.
``clock_result.png``
    The implied primary clock by each reference, against the stored value and
    its stated uncertainty.

Usage::

    python3 bench/plot_clock_validation.py \
        --transfer bench/evidence/clock_transfer_2026-11-21T212755.json \
        --bitscope bench/evidence/bitscope_reference_2026-11-21T212755.json \
        --ntp bench/evidence/ntp_bracket_2026-11-21T212755.json \
        --out-dir docs/_static
"""

import argparse
import importlib.util
import json
import sys
from pathlib import Path

import numpy as np

_HERE = Path(__file__).parent


def _load(name):
    spec = importlib.util.spec_from_file_location(name, _HERE / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


ct = _load("clock_transfer")
mr = _load("measure_reference")


def results(transfer, bitscope, ntp=None):
    """Return the implied clock by each reference, with what it rests on.

    Parameters
    ----------
    transfer, bitscope : dict
        Evidence records from ``clock_transfer.py`` and ``measure_reference.py``.
    ntp : dict, optional
        An NTP bracket record; adds the NTP-corrected monotonic reference.

    Returns
    -------
    list of dict
        One per reference: ``name``, ``d9_hz``, ``clock_hz``, ``ppm`` against
        the stored clock.
    """
    stored = bitscope["stored_clock_hz"]
    measured = bitscope["summary"]["mean_hz"]
    refs = [
        ("time.time()", transfer["time_time"]["d9_hz"]),
        ("time.monotonic()", transfer["monotonic"]["d9_hz"]),
    ]
    if ntp is not None:
        refs.append(
            (
                "monotonic, NTP-corrected",
                ct.correct_frequency(transfer["monotonic"]["d9_hz"], ntp["monotonic_ppm"]),
            )
        )
    out = []
    for name, d9 in refs:
        clock = mr.implied_clock_hz(stored, d9, measured)
        out.append(
            {"name": name, "d9_hz": d9, "clock_hz": clock, "ppm": (clock / stored - 1) * 1e6}
        )
    return out


def _residuals(t, seq):
    t = np.asarray(t, dtype=float)
    s = np.asarray(seq, dtype=float)
    slope, icept = np.polyfit(s, t, 1)
    return t - (slope * s + icept)


def plot(transfer, bitscope, ntp, out_dir):
    """Write the three figures into ``out_dir``."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    raw = transfer["marks_raw"]
    seq = np.asarray(raw["seq"], dtype=float)
    clocks = {
        "time.monotonic()": (np.asarray(raw["t_monotonic_s"]), "#1f77b4"),
        "time.time()": (np.asarray(raw["t_time_s"]), "#d62728"),
    }

    # -- the transfer --------------------------------------------------------
    nrows = 3 if ntp is not None else 2
    fig, axes = plt.subplots(nrows, 1, figsize=(8, 2.6 * nrows), constrained_layout=True)
    period_nominal = 10_000 / ct.NOMINAL_D9_HZ  # 10 000 D9 cycles per mark: 1 s
    for name, (t, colour) in clocks.items():
        elapsed = t - t[0]
        lead_ms = (elapsed - (seq - seq[0]) * period_nominal) * 1e3
        fit = ct.fit_rate(t, raw["seq"])
        axes[0].plot(
            elapsed / 60,
            lead_ms,
            ".",
            ms=2,
            color=colour,
            label=f"{name}: D9 = {fit.d9_hz:.4f} Hz ± {fit.d9_hz_sigma:.4f}",
        )
        axes[1].plot(elapsed / 60, _residuals(t, raw["seq"]) * 1e3, ".", ms=2, color=colour)
    axes[0].set_ylabel("arrival - nominal 1 s/mark (ms)")
    axes[0].set_title("Uno marks against the host clocks: the slope is the crystal's error")
    axes[0].legend(fontsize=8, loc="upper left")
    axes[1].set_ylabel("residual about fit (ms)")
    axes[1].set_title("Residuals: USB arrival jitter, plus any rate change of the host clock")
    axes[1].set_xlabel("minutes into run")
    if ntp is not None:
        t0 = raw["t_monotonic_s"][0]
        for side, marker in (("before", "o"), ("after", "s")):
            q = ntp[side]
            axes[2].errorbar(
                [(x["t_monotonic_s"] - t0) / 60 for x in q],
                [x["offset_s"] * 1e3 for x in q],
                yerr=[x["error_s"] * 1e3 for x in q],
                fmt=marker,
                color="#2ca02c",
                capsize=2,
                label=f"sntp {side}",
            )
        axes[2].set_ylabel("NTP - time.time() (ms)")
        axes[2].set_xlabel("minutes from first mark")
        axes[2].set_title(
            f"NTP bracket over {ntp['baseline_s']:.0f} s: monotonic "
            f"{ntp['monotonic_ppm']:+.2f} ppm, time.time() {ntp['time_ppm']:+.2f} ppm "
            f"(± {ntp['sigma_ppm']:.2f})"
        )
        axes[2].legend(fontsize=8)
    fig.savefig(out_dir / "clock_transfer.png", dpi=120)
    plt.close(fig)

    # -- the BitScope readings -----------------------------------------------
    rows = [r for r in bitscope["rows"] if r[4]]
    tcol = 1 if rows[0][1] is not None else 0
    t = np.array([r[tcol] for r in rows])
    f = np.array([r[2] for r in rows])
    mean = f.mean()
    centres, means = mr.block_means(t, f)
    s = bitscope["summary"]
    fig, (ax, hx) = plt.subplots(
        1, 2, figsize=(9, 3.2), width_ratios=(3, 1), sharey=True, constrained_layout=True
    )
    ppm = (f / mean - 1) * 1e6
    ax.plot((t - t[0]) / 60, ppm, ".", ms=1, alpha=0.15, color="#7f7f7f", label="each capture")
    ax.plot(
        (centres - t[0]) / 60,
        (means / mean - 1) * 1e6,
        "o-",
        color="#1f77b4",
        ms=4,
        label="one-minute means",
    )
    ax.set_xlabel("minutes into run")
    ax.set_ylabel(f"D9 - {mean:.4f} Hz (ppm)")
    ax.set_title(
        f"{bitscope['label']} reads D9 on its stored clock: n = {s['n']}, "
        f"drift {s['drift_ppm']:+.1f} ppm over the run"
    )
    ax.legend(fontsize=8, loc="lower left")
    hx.hist(ppm, bins=80, orientation="horizontal", color="#7f7f7f")
    hx.set_xlabel("captures")
    lim = np.percentile(np.abs(ppm), 99.5) * 1.2
    ax.set_ylim(-lim, lim)
    fig.savefig(out_dir / "clock_bitscope.png", dpi=120)
    plt.close(fig)

    # -- the result ----------------------------------------------------------
    res = results(transfer, bitscope, ntp)
    stored = bitscope["stored_clock_hz"]
    fig, ax = plt.subplots(figsize=(8, 2.8), constrained_layout=True)
    ax.axvspan(-25, 25, color="#1f77b4", alpha=0.12, label="stored value ± 25 ppm")
    ax.axvline(0, color="#1f77b4", lw=1)
    for i, r in enumerate(res):
        ax.plot(r["ppm"], i, "o", color="#d62728" if "time.time" in r["name"] else "#2ca02c")
        ax.annotate(
            f"{r['clock_hz']:,.0f} Hz ({r['ppm']:+.1f} ppm)",
            (r["ppm"], i),
            textcoords="offset points",
            xytext=(8, -3),
            fontsize=8,
        )
    ax.set_yticks(range(len(res)), [r["name"] for r in res])
    ax.set_xlim(-40, 40)
    ax.set_ylim(-0.7, len(res) - 0.3)
    ax.set_xlabel(f"implied primary clock against stored {stored:,.0f} Hz (ppm)")
    ax.set_title("Implied primary clock, by host-clock reference")
    ax.legend(fontsize=8, loc="lower right")
    fig.savefig(out_dir / "clock_result.png", dpi=120)
    plt.close(fig)


def main(argv=None):
    """Write the figures and print the numbers."""
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--transfer", type=Path, required=True)
    ap.add_argument("--bitscope", type=Path, required=True)
    ap.add_argument("--ntp", type=Path, default=None)
    ap.add_argument("--out-dir", type=Path, default=Path("docs/_static"))
    args = ap.parse_args(argv)
    transfer = json.loads(args.transfer.read_text())
    bitscope = json.loads(args.bitscope.read_text())
    ntp = json.loads(args.ntp.read_text()) if args.ntp else transfer.get("ntp_bracket")
    if "marks_raw" not in transfer:
        print(f"{args.transfer} predates raw marks; it cannot be plotted", file=sys.stderr)
        return 1
    plot(transfer, bitscope, ntp, args.out_dir)
    s = bitscope["summary"]
    print(
        f"bitscope: n={s['n']} excluded={bitscope['excluded_no_signal']} "
        f"mean={s['mean_hz']:.4f} Hz sem={s['sem_hz']:.5f} block_sem={s['block_sem_hz']:.5f} "
        f"({s['block_sem_hz'] / s['mean_hz'] * 1e6:.2f} ppm) drift={s['drift_ppm']:+.2f} ppm"
    )
    for k in ("time_time", "monotonic"):
        r = transfer[k]
        print(
            f"transfer {k}: d9={r['d9_hz']:.4f} ± {r['d9_hz_sigma']:.4f} Hz "
            f"({r['ppm_sigma']:.3f} ppm) rms={r['residual_rms_s'] * 1e3:.2f} ms"
        )
    if ntp:
        print(
            f"ntp: baseline={ntp['baseline_s']:.1f} s mono={ntp['monotonic_ppm']:+.2f} "
            f"wall={ntp['time_ppm']:+.2f} sigma={ntp['sigma_ppm']:.2f} ppm"
        )
    for r in results(transfer, bitscope, ntp):
        print(
            f"{r['name']}: d9={r['d9_hz']:.4f} "
            f"clock={r['clock_hz']:.0f} Hz ({r['ppm']:+.2f} ppm)"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
