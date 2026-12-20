#!/usr/bin/env python3
"""Measure which warm-up settles dual-channel analog capture's channel order.

Throwaway bench tooling. ``capture()`` discards one full capture, armed with
the caller's trigger, on entering dual-channel mode (C-13). The mixed modes
showed that a short free-running capture plus a 2-sample *dump* settles the
order, and that the capture alone does not (ARCHITECTURE, "Mixed capture,
measured"). This checks the same for the analog chop modes.

**Bench:** the generator on CHA (the loopback) and a steady level on CHB ---
the mixed bench's idle Uno line does, about 4.7 V. Each trial takes a
one-channel capture, then a warm-up variant, then the dual capture that
counts, and records whether CHA and CHB came back swapped.

    python3 spike/probe_dual_warm_up.py --serial <serial>
"""

from __future__ import annotations

import argparse
import dataclasses
import datetime
import json
import sys
import time
from pathlib import Path

import numpy as np
from _port import add_port_arguments, resolve_port

from bitscope import Scope
from bitscope.capture import (
    TraceStatus,
    _capture_once,
    _configure_registers,
    _dump_registers,
    capture,
    plan_capture,
)
from bitscope.generator import Waveform

EVIDENCE = Path(__file__).resolve().parent.parent / "bench" / "evidence"

#: (label, period_s, nsamples) planned as each dual analog mode.
MODES = [("AnalogChop", 2000 * 20 / 40e6, 2000), ("MacroChop", 2000 * 100 / 40e6, 2000)]


def warm_up(vm, plan, variant):
    """Run one warm-up variant before the capture that counts."""
    model = vm.model()
    if variant == "none":
        return
    if variant == "full":
        _capture_once(
            vm,
            channels=("A", "B"),
            period_s=plan_args["period_s"],
            nsamples=plan_args["nsamples"],
            awg_running=True,
            timeout_s=0.05,
        )
        return
    short = dataclasses.replace(plan, clock_scale=1, nsamples=64, trace_intro=0, trace_outro=64)
    registers = _configure_registers(
        model,
        short,
        requested=["A", "B"],
        trigger_channel="A",
        trigger_level=0.5,
        trigger_falling=False,
        timeout_s=0.001,
        converter_lo=None,
        converter_hi=None,
        awg_running=True,
        analog_filter=True,
    )
    registers.update(SpockOption=0, TriggerLogic=0x00, TriggerMask=0xFF, KitchenSinkA=0)
    with vm.transaction(then=b">UD"):
        vm.set_registers(**registers)
    while vm.trace_status()[0] == TraceStatus.Wait:
        pass
    address = vm.read_reply_int()
    address -= address % 2
    if variant == "short":
        return
    width = plan.mode.sample_width
    with vm.transaction(then=b">"):
        vm.set_registers(
            **_dump_registers(
                plan,
                address=address,
                buffer_width=model.get("capture_buffer_bytes") // width,
                dump_channel=0,
                per_channel=2,
            )
        )
    vm.analog_dump_binary()
    vm.read_bytes(2 * width)


plan_args: dict = {}


def main(argv=None):
    """Run every variant in every dual mode; keep the tallies as evidence."""
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    add_port_arguments(ap)
    ap.add_argument("--trials", type=int, default=30)
    args = ap.parse_args(argv)
    scope = Scope(resolve_port(ap, args))
    vm = scope.vm
    log = {"probe": "dual_warm_up", "started": datetime.datetime.now().isoformat(), "runs": []}
    try:
        scope.generate(5000.0, Waveform.SQUARE, 0.0, 3.3, min_samples=8)
        for label, period_s, nsamples in MODES:
            plan_args.update(period_s=period_s, nsamples=nsamples)
            plan = plan_capture(
                vm.model(), period_s=period_s, nsamples=nsamples, analog_channels=2
            )
            assert plan.mode.trace_mode.name == label, plan.mode.trace_mode.name
            for variant in ("none", "full", "short", "short+dump"):
                swapped, warm_ms = 0, []
                for _ in range(args.trials):
                    capture(
                        vm,
                        ("A",),
                        period_s=1e-3,
                        nsamples=1000,
                        timeout_s=0.02,
                        awg_running=True,
                    )
                    t0 = time.monotonic()
                    warm_up(vm, plan, variant)
                    warm_ms.append((time.monotonic() - t0) * 1e3)
                    result = _capture_once(
                        vm,
                        channels=("A", "B"),
                        period_s=period_s,
                        nsamples=nsamples,
                        awg_running=True,
                        timeout_s=0.05,
                    )
                    a = np.asarray(result["A"].samples, float)
                    b = np.asarray(result["B"].samples, float)
                    swapped += int(np.ptp(a) < np.ptp(b))
                print(
                    f"{label:10s} {variant:10s}: swapped {swapped}/{args.trials}, "
                    f"warm-up {np.median(warm_ms):.0f} ms",
                    flush=True,
                )
                log["runs"].append(
                    {
                        "mode": label,
                        "variant": variant,
                        "swapped": swapped,
                        "trials": args.trials,
                        "warm_ms": float(np.median(warm_ms)),
                    }
                )
    finally:
        scope.stop_generator()
        scope.close()
        out = EVIDENCE / f"dual_warm_up_{datetime.datetime.now():%Y-%m-%dT%H%M%S}.json"
        out.write_text(json.dumps(log) + "\n")
        print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
