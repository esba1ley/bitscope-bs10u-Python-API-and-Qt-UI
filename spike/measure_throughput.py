#!/usr/bin/env python3
"""Measure how fast captures can actually be repeated.

The GUI's interaction model depends on this number and it has never been
measured. A capture is roughly eight USB round trips plus a bulk transfer, so
the question is which dominates: per-exchange latency or data volume.

The discriminator is to vary one at a time. If time is flat against sample
count, latency dominates and the lever is fewer exchanges. If it grows with
sample count, the transfer dominates and the lever is fewer samples.

FTDI bridges default to a 16 ms latency timer before flushing a short packet.
If that is in force it puts a hard floor near 8 fps regardless of anything this
driver does, so the trivial-command timing below is the key number.

Requires the generator jumpered to the channel under test; the script drives it
and stops it on the way out.
"""

import argparse
import statistics
import sys
import time

from bitscope import Scope
from bitscope.capture import capture


def timed(fn, repeats):
    """Run something repeatedly and return (median, best, worst) in seconds."""
    samples = []
    for _ in range(repeats):
        start = time.perf_counter()
        fn()
        samples.append(time.perf_counter() - start)
    return statistics.median(samples), min(samples), max(samples)


def main(argv=None):
    """Time a trivial exchange, then captures of varying size and channel count."""
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("port", nargs="?", default=None)
    ap.add_argument("-c", "--channel", default="B", choices=("A", "B"))
    ap.add_argument("-r", "--repeats", type=int, default=15)
    args = ap.parse_args(argv)

    scope = Scope(args.port) if args.port else Scope.discover()
    vm = scope.vm
    try:
        print(f"{scope!r}\n")
        scope.generate(1000.0)

        # 1. One command, one reply. This is the per-exchange floor.
        med, lo, hi = timed(vm.revision, args.repeats * 4)
        print("  per-exchange latency (one '?' command + reply)")
        print(f"    median {med * 1e3:7.2f} ms   best {lo * 1e3:6.2f}   worst {hi * 1e3:6.2f}")
        if med > 8e-3:
            print("    ^ consistent with a 16 ms FTDI latency timer")
        elif med > 2e-3:
            print("    ^ moderate; latency timer may be reduced but still significant")
        else:
            print("    ^ low; per-exchange latency is not the bottleneck")

        # 2. A register read, which costs two exchanges.
        med2, *_ = timed(lambda: vm.get_register("ClockTicks"), args.repeats * 2)
        print(
            f"\n  two-exchange register read: median {med2 * 1e3:.2f} ms "
            f"({med2 / med:.1f}x the single exchange)"
        )

        # 3. Captures: vary sample count with everything else fixed.
        print("\n  single-channel capture, varying sample count")
        print(f"    {'samples':>8s} {'median':>10s} {'rate':>10s}  {'us/sample':>10s}")
        print("    " + "-" * 46)
        for n in (100, 250, 500, 1000, 2000, 4000):

            def grab(n=n):
                capture(
                    vm,
                    channels=(args.channel,),
                    period_s=2e-3,
                    nsamples=n,
                    trigger_level=0.5,
                    timeout_s=0.05,
                    awg_running=True,
                )

            med_n, *_ = timed(grab, args.repeats)
            print(
                f"    {n:8d} {med_n * 1e3:9.1f}ms {1 / med_n:8.1f}/s  {med_n / n * 1e6:10.1f}"
            )

        # 4. One channel versus two.
        print("\n  channel count, 1000 samples")
        for channels in ((args.channel,), ("A", "B")):

            def grab(channels=channels):
                capture(
                    vm,
                    channels=channels,
                    period_s=2e-3,
                    nsamples=1000,
                    trigger_level=0.5,
                    timeout_s=0.05,
                    awg_running=True,
                )

            med_c, *_ = timed(grab, args.repeats)
            print(
                f"    {channels!s:12s} median {med_c * 1e3:7.1f} ms  "
                f"{1 / med_c:6.1f} captures/s"
            )
    finally:
        scope.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
