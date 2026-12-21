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
import datetime
import json
import sys
import time
from pathlib import Path

import numpy as np
from _port import add_port_arguments, resolve_port

from bitscope import Scope
from bitscope.capture import (
    _capture_once,
    capture,
    plan_capture,
)
from bitscope.generator import Waveform

EVIDENCE = Path(__file__).resolve().parent.parent / "bench" / "evidence"

#: Every two-channel mode, as (label, kind, period_s, nsamples).
ALL_MODES = [
    ("AnalogChop", "analog", 2000 * 20 / 40e6, 2000),
    ("AnalogFastChop", "analog", 2000 * 10 / 40e6, 2000),
    ("AnalogShotChop", "analog", 2000 * 4 / 40e6, 2000),
    ("MacroChop", "analog", 2000 * 100 / 40e6, 2000),
    ("MixedChop", "mixed", 4000 * 24 / 40e6, 4000),
    ("MixedFastChop", "mixed", 4000 * 10 / 40e6, 4000),
    ("MixedShotChop", "mixed", 4000 * 4 / 40e6, 4000),
]


def shipped(vm, kind, period_s, nsamples):
    """Run the driver's own warm-up for this request; return its plan."""
    import inspect

    from bitscope.capture import (
        _dual_warm_up,
        _mixed_setup,
        _mixed_warm_up_registers,
        _settle_channel_order,
        capture_mixed,
    )

    if kind == "analog":
        _dual_warm_up(
            vm,
            channels=("A", "B"),
            period_s=period_s,
            nsamples=nsamples,
            trigger=None,
            trigger_level=0.5,
            trigger_falling=False,
            trigger_position=0.25,
            timeout_s=0.05,
            converter_lo=None,
            converter_hi=None,
            awg_running=True,
            analog_filter=True,
        )
        return
    defaults = {
        k: v.default
        for k, v in inspect.signature(capture_mixed).parameters.items()
        if k != "vm"
    }
    defaults.update(
        channels=("A", "B"),
        period_s=period_s,
        nsamples=nsamples,
        timeout_s=0.05,
        awg_running=True,
    )
    model = vm.model()
    plan, registers, _kind = _mixed_setup(model, **defaults)
    _settle_channel_order(vm, plan, _mixed_warm_up_registers(model, plan, registers))


def real_capture(vm, kind, period_s, nsamples):
    """Take the capture that counts, with no warm-up of its own; return (A, B)."""
    import inspect

    from bitscope.capture import _mixed_once, _mixed_setup, capture_mixed

    if kind == "analog":
        result = _capture_once(
            vm,
            channels=("A", "B"),
            period_s=period_s,
            nsamples=nsamples,
            awg_running=True,
            timeout_s=0.05,
        )
        return result["A"].samples, result["B"].samples
    defaults = {
        k: v.default
        for k, v in inspect.signature(capture_mixed).parameters.items()
        if k != "vm"
    }
    defaults.update(
        channels=("A", "B"),
        period_s=period_s,
        nsamples=nsamples,
        timeout_s=0.05,
        awg_running=True,
    )
    model = vm.model()
    plan, registers, kind_ = _mixed_setup(model, **defaults)
    result = _mixed_once(vm, model, plan, registers, kind_, ["A", "B"])
    return result.analog["A"].samples, result.analog["B"].samples


def main(argv=None):
    """Measure entry swaps with no warm-up and with the shipped one, every dual mode.

    The first version of this probe (its evidence ``dual_warm_up_2026-12-20T095504``)
    compared hand-built variants with ``TraceIntro`` 0; this one runs the
    driver's own warm-up, so the evidence describes what ships.
    """
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    add_port_arguments(ap)
    ap.add_argument("--trials", type=int, default=30)
    args = ap.parse_args(argv)
    scope = Scope(resolve_port(ap, args))
    vm = scope.vm
    log = {
        "probe": "dual_warm_up_shipped",
        "started": datetime.datetime.now().isoformat(),
        "runs": [],
    }
    try:
        scope.generate(5000.0, Waveform.SQUARE, 0.0, 3.3, min_samples=8)
        for label, kind, period_s, nsamples in ALL_MODES:
            plan = plan_capture(
                vm.model(),
                period_s=period_s,
                nsamples=nsamples,
                analog_channels=2,
                logic=kind == "mixed",
            )
            assert plan.mode.trace_mode.name == label, plan.mode.trace_mode.name
            for variant in ("none", "shipped"):
                swapped, warm_ms = 0, []
                for _ in range(args.trials):
                    if kind == "analog":
                        capture(
                            vm,
                            ("A",),
                            period_s=1e-3,
                            nsamples=1000,
                            timeout_s=0.02,
                            awg_running=True,
                        )
                    else:
                        from bitscope.capture import capture_logic

                        capture_logic(
                            vm, period_s=2e-3, nsamples=1000, timeout_s=0.02, awg_running=True
                        )
                    t0 = time.monotonic()
                    if variant == "shipped":
                        shipped(vm, kind, period_s, nsamples)
                    warm_ms.append((time.monotonic() - t0) * 1e3)
                    a, b = real_capture(vm, kind, period_s, nsamples)
                    swapped += int(np.ptp(np.asarray(a, float)) < np.ptp(np.asarray(b, float)))
                print(
                    f"{label:14s} {variant:8s}: swapped {swapped}/{args.trials}, "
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
        out = EVIDENCE / f"dual_warm_up_shipped_{datetime.datetime.now():%Y-%m-%dT%H%M%S}.json"
        out.write_text(json.dumps(log) + "\n")
        print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
