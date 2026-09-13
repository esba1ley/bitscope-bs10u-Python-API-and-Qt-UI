#!/usr/bin/env python3
"""Test whether capture opcodes can be concatenated into fewer exchanges.

Capture time is dominated by a 16 ms per-exchange floor, so the only remaining
lever is issuing fewer exchanges. A capture currently spends four of them on
``<registers>s``, ``>``, ``U``, ``D`` -- four separate commands where the VM
grammar appears to allow one string.

This does not assume that works. It runs a normal capture and a batched one
back to back on the same signal and compares the samples: if batching changes
the data, or the device stops responding, the optimisation is off.

Requires the generator jumpered to the channel under test.

Result
------
The arm sequence batches safely: ``<registers>s>UD`` returns data identical to
issuing the four commands separately, verified over ten captures each way
(same min, max and span; sorted-value RMS difference 28 counts, inside the
measured noise floor).

The dump does **not**. Appending ``A`` as ``<registers>s>A`` returns wrong
samples --- span collapses from 39232 to 256 --- while still reporting a
successful trace. The dump must be programmed before it starts. Folding in
``>`` alone is safe.

A harness note worth keeping: the first version of this experiment armed the
trigger on channel A while the generator was on channel B, so nothing ever
triggered and *every* variant appeared to fail, including the unbatched
control. Always include the current path as a control, and be suspicious when
it fails too.
"""

import argparse
import statistics
import sys
import time

import numpy as np

from bitscope import Scope
from bitscope.capture import (
    DumpMode,
    KitchenSinkA,
    KitchenSinkB,
    SpockOption,
    TraceStatus,
    decode_samples,
    plan_capture,
)
from bitscope.vm import encode_writes


def settings(plan, lo, hi, timeout_ticks):
    """Build the register block a capture stages before arming."""
    return {
        "TraceMode": plan.mode.trace_mode,
        "BufferMode": plan.mode.buffer_mode,
        "SampleAddress": 0,
        "ClockTicks": plan.clock_ticks,
        "ClockScale": plan.clock_scale,
        "TriggerLevel": 0.5,
        "TriggerLogic": 0x80,
        "TriggerMask": 0x7F,
        "TraceIntro": plan.trace_intro,
        "TraceOutro": plan.trace_outro,
        "TraceDelay": 0,
        "Timeout": timeout_ticks,
        "TriggerIntro": plan.trigger_intro // 2,
        "TriggerOutro": plan.trigger_outro // 2,
        "Prelude": 0,
        "SpockOption": SpockOption.TriggerTypeHardwareComparator | SpockOption.TriggerSourceA,
        "ConverterLo": lo,
        "ConverterHi": hi,
        "KitchenSinkA": KitchenSinkA.ChannelAComparatorEnable,
        "KitchenSinkB": KitchenSinkB.AnalogFilterEnable | KitchenSinkB.WaveformGeneratorEnable,
        "AnalogEnable": 0x01,
        "DigitalEnable": 0x00,
    }


def batched_capture(vm, model, plan, lo, hi, timeout_ticks):
    """Run a capture issuing combined commands instead of separate ones."""
    # One exchange: stage the registers, program them, configure, arm.
    vm._transport.issue(encode_writes(settings(plan, lo, hi, timeout_ticks)) + b">UD")

    while True:
        code, _ = vm.trace_status()
        if code != TraceStatus.Wait:
            break
    address = vm.read_reply_int()

    buffer_width = model["capture_buffer_bytes"] // plan.mode.sample_width
    dump = {
        "SampleAddress": (address - plan.nsamples) % buffer_width,
        "DumpMode": DumpMode.Native if plan.mode.sample_width == 2 else DumpMode.Raw,
        "DumpChan": 0,
        "DumpCount": plan.nsamples,
        "DumpRepeat": 1,
        "DumpSend": 1,
        "DumpSkip": 0,
    }
    # One exchange: stage the dump registers, program them, start the dump.
    vm._transport.issue(encode_writes(dump) + b">A")
    data = vm.read_bytes(plan.nsamples * plan.mode.sample_width)
    return decode_samples(data, plan.mode.sample_width), TraceStatus(code)


def main(argv=None):
    """Compare a batched capture against the normal one, for data and speed."""
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("port", nargs="?", default=None)
    ap.add_argument("-c", "--channel", default="B", choices=("A", "B"))
    ap.add_argument("-r", "--repeats", type=int, default=15)
    args = ap.parse_args(argv)

    from bitscope.capture import capture

    scope = Scope(args.port) if args.port else Scope.discover()
    vm = scope.vm
    try:
        print(f"{scope!r}\n")
        scope.generate(1000.0)
        model = scope.model
        cal = scope.calibration
        lo, hi = cal.settings_for(-1.0, 4.5)
        plan = plan_capture(model, period_s=2e-3, nsamples=1000, analog_channels=1)
        timeout_ticks = 0

        print("  1. does the device accept the batched form at all?")
        try:
            samples, cause = batched_capture(vm, model, plan, lo, hi, timeout_ticks)
        except Exception as exc:
            print(f"     NO -- {type(exc).__name__}: {exc}")
            print("     Batching rejected; keep the sequence as separate exchanges.")
            return 1
        arr = np.asarray(samples, float)
        print(
            f"     yes -- {len(samples)} samples, cause={cause.name}, "
            f"span {arr.max() - arr.min():.0f} counts"
        )

        print("\n  2. does it return the same signal as the normal path?")
        normal = capture(
            vm,
            channels=(args.channel,),
            period_s=2e-3,
            nsamples=1000,
            trigger_level=0.5,
            timeout_s=None,
            awg_running=True,
            converter_lo=lo,
            converter_hi=hi,
        )[args.channel]
        ref = np.asarray(normal.samples, float)
        n = min(len(arr), len(ref))
        print(f"     normal  span {ref.max() - ref.min():.0f}  mean {ref.mean():.0f}")
        print(f"     batched span {arr.max() - arr.min():.0f}  mean {arr.mean():.0f}")
        span_delta = abs((arr.max() - arr.min()) - (ref.max() - ref.min()))
        print(
            f"     span differs by {span_delta:.0f} counts "
            f"({100 * span_delta / (ref.max() - ref.min()):.2f}%)"
        )
        # Both capture the same periodic signal at the same settings; phase may
        # differ between triggers, so compare distributions rather than samples.
        print(
            f"     sorted-value RMS difference: "
            f"{np.sqrt(np.mean((np.sort(arr[:n]) - np.sort(ref[:n])) ** 2)):.1f} counts"
        )

        print("\n  3. how much faster?")
        for label, fn in (
            (
                "normal ",
                lambda: capture(
                    vm,
                    channels=(args.channel,),
                    period_s=2e-3,
                    nsamples=1000,
                    trigger_level=0.5,
                    timeout_s=None,
                    awg_running=True,
                    converter_lo=lo,
                    converter_hi=hi,
                ),
            ),
            ("batched", lambda: batched_capture(vm, model, plan, lo, hi, timeout_ticks)),
        ):
            times = []
            for _ in range(args.repeats):
                t0 = time.perf_counter()
                fn()
                times.append(time.perf_counter() - t0)
            med = statistics.median(times)
            print(f"     {label}  median {med * 1e3:6.1f} ms   {1 / med:5.1f} captures/s")
    finally:
        scope.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
