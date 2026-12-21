"""Which warm-up dump settles the two-channel mixed channel order? (2026-12-20)

Entry from logic each trial; the warm-up is the short free-running capture,
followed by one of several dumps; then the real capture, checked for a swap.
"""

import sys, json, time, datetime

sys.path.insert(0, ".")
import numpy as np
from bitscope import Scope
from bitscope.capture import (
    _mixed_setup,
    _mixed_warm_up_registers,
    _mixed_warm_up,
    _mixed_once,
    _dump_registers,
    capture_mixed,
    capture_logic,
    TraceStatus,
)
from bitscope.generator import Waveform
import inspect

scope = Scope(serial="BSVXIUHK")
vm = scope.vm
model = vm.model()
d = {k: v.default for k, v in inspect.signature(capture_mixed).parameters.items() if k != "vm"}
d.update(
    channels=("A", "B"),
    period_s=4000 * 24 / 40e6,
    nsamples=4000,
    timeout_s=0.05,
    awg_running=True,
)
plan, regs, kind = _mixed_setup(model, **d)
warm = _mixed_warm_up_registers(model, plan, regs)


def dump(chan, count, address):
    with vm.transaction(then=b">"):
        vm.set_registers(
            **_dump_registers(
                plan, address=address, buffer_width=6144, dump_channel=chan, per_channel=count
            )
        )
    vm.analog_dump_binary()
    vm.read_bytes(count)


def run_warm(variant):
    with vm.transaction(then=b">UD"):
        vm.set_registers(**warm)
    while vm.trace_status()[0] == TraceStatus.Wait:
        pass
    address = vm.read_reply_int()
    address -= address % 2
    if variant == "none":
        return
    if variant in ("analog 2", "analog 32"):
        n = int(variant.split()[1])
        for c in (0, 1):
            dump(c, n, address)
    if variant == "chan0 2":
        dump(0, 2, address)
    if variant == "logic 2":
        dump(128, 2, address)
    if variant == "all 32":
        for c in (0, 1, 128):
            dump(c, 32, address)


log = {}
try:
    scope.generate(5000.0, Waveform.SQUARE, 0.0, 3.3, min_samples=8)
    for variant in ("none", "chan0 2", "logic 2", "analog 2", "analog 32", "all 32"):
        bad = 0
        t_warm = []
        for trial in range(20):
            capture_logic(vm, period_s=2e-3, nsamples=1000, timeout_s=0.02, awg_running=True)
            t0 = time.monotonic()
            run_warm(variant)
            t_warm.append(time.monotonic() - t0)
            r = _mixed_once(vm, model, plan, regs, kind, ["A", "B"])
            a = np.asarray(r.analog["A"].samples)
            b = np.asarray(r.analog["B"].samples)
            bad += int(np.ptp(a) < np.ptp(b))
        log[variant] = {"swapped": bad, "warm_ms": float(np.median(t_warm) * 1e3)}
        print(
            f"{variant:10s}: swapped {bad}/20, warm-up {np.median(t_warm) * 1e3:.0f} ms",
            flush=True,
        )
finally:
    scope.stop_generator()
    scope.close()
    out = (
        f"bench/evidence/mixed_probe_warmupdump_{datetime.datetime.now():%Y-%m-%dT%H%M%S}.json"
    )
    open(out, "x").write(json.dumps(log) + "\n")
    print("wrote", out)
