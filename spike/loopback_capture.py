#!/usr/bin/env python3
"""Drive the waveform generator and capture it on channel A.

Requires the AWG output pin jumpered to CHA, with their grounds tied.

Enables the generator, so a pin is driven. Register state is volatile, and the
generator is stopped on the way out even if the capture fails.
"""

import argparse
import sys

from _port import add_port_arguments, resolve_port

from bitscope import SerialLink, Transport, VirtualMachine, Waveform
from bitscope.capture import capture
from bitscope.generator import start_waveform, stop_waveform


def main(argv=None):
    """Run one loopback capture and report what came back."""
    ap = argparse.ArgumentParser(description=__doc__)
    add_port_arguments(ap)
    ap.add_argument("-f", "--frequency", type=float, default=1000.0)
    ap.add_argument("-n", "--nsamples", type=int, default=1000)
    ap.add_argument("-p", "--period", type=float, default=4e-3)
    args = ap.parse_args(argv)

    vm = VirtualMachine(Transport(SerialLink(resolve_port(ap, args))))
    try:
        vm.reset()
        print(f"revision : {vm.revision()}")

        plan = start_waveform(vm, args.frequency, Waveform.SINE, low_v=0.0, high_v=3.3)
        print(f"generator: {plan.actual_frequency_hz:.3f} Hz requested {args.frequency} Hz")
        print(f"           clock={plan.clock} size={plan.size} nwaves={plan.nwaves}")

        try:
            grabbed = capture(
                vm,
                period_s=args.period,
                nsamples=args.nsamples,
                trigger_level=0.5,
                trigger_position=0.25,
                timeout_s=0.1,
                awg_running=True,
            )
        finally:
            stop_waveform(vm)

        result = grabbed["A"]
        lo, hi = min(result.samples), max(result.samples)
        print(
            f"\ncapture  : {len(result)} samples, {result.sample_width}-byte, "
            f"cause={result.cause.name}"
        )
        print(
            f"           mode={result.plan.mode.trace_mode.name} "
            f"ticks={result.clock_ticks} scale={result.clock_scale}"
        )
        print(
            f"           rate={result.sample_rate_sa_per_s:,.0f} Sa/s "
            f"(verified={result.sample_rate_is_verified})"
        )
        print(f"           trigger_index={result.trigger_index}")
        print(
            f"           range: {lo}..{hi} of 0..{result.full_scale} "
            f"({100 * (hi - lo) / result.full_scale:.1f}% of full scale)"
        )
        for note in result.notes:
            print(f"  note: {note}")
        print(f"\nfirst 16 : {result.samples[:16]}")
        if hi == lo:
            print("\nFLAT: no signal seen. Is the AWG pin jumpered to CHA?")
        return 0
    finally:
        vm.close()


if __name__ == "__main__":
    sys.exit(main())
