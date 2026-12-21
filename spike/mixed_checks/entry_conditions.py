"""Why did mixed entry swap 15/15 on 2026-12-20 morning but 0/30 that night?

Entry from a logic capture, no warm-up, then one MixedChop capture under each
condition; 20 trials each. Run from the repository root.
"""

import sys, json, datetime, inspect

sys.path.insert(0, "spike")
import numpy as np, probe_mixed as pm
from bitscope import Scope
from bitscope.capture import capture_logic, capture_mixed, _mixed_setup, _mixed_once
from bitscope.generator import Waveform

scope = Scope(serial="BSVXIUHK")
vm = scope.vm
model = vm.model()
D = {k: v.default for k, v in inspect.signature(capture_mixed).parameters.items() if k != "vm"}


def driver(**over):
    req = dict(
        D,
        channels=("A", "B"),
        period_s=4000 * 24 / 40e6,
        nsamples=4000,
        timeout_s=0.05,
        awg_running=True,
    )
    req.update(over)
    plan, regs, kind = _mixed_setup(model, **req)
    r = _mixed_once(vm, model, plan, regs, kind, ["A", "B"])
    return r.analog["A"].samples, r.analog["B"].samples, regs["TraceIntro"]


def probe_arm():
    mode, buf, _a, _t = pm.MODES["MixedChop"]
    _c, _ts, addr = pm.arm(
        vm, mode=mode, buffer_mode=buf, analog_enable=3, ticks=24, nsamples=4000
    )
    ch, _l = pm.mixed_dumps(vm, "MixedChop", 24, 4000, addr)
    return ch[0], ch[1], 1000


conditions = {
    "driver free-run": lambda: driver(),
    "driver trigger A": lambda: driver(trigger="A"),
    "driver trigger L0": lambda: driver(trigger="L0"),
    "probe arm (as order.py)": probe_arm,
}
log = {}
try:
    scope.generate(5000.0, Waveform.SQUARE, 0.0, 3.3, min_samples=8)
    for name, run in conditions.items():
        bad = 0
        for _ in range(20):
            capture_logic(vm, period_s=2e-3, nsamples=1000, timeout_s=0.05, awg_running=True)
            a, b, intro = run()
            bad += int(np.ptp(np.asarray(a, float)) < np.ptp(np.asarray(b, float)))
        log[name] = {"swapped": bad, "trials": 20, "trace_intro": intro}
        print(f"{name:26s} TraceIntro {intro:5d}: swapped {bad}/20", flush=True)
finally:
    scope.stop_generator()
    scope.close()
    out = f"bench/evidence/mixed_probe_entry_conditions_{datetime.datetime.now():%Y-%m-%dT%H%M%S}.json"
    open(out, "x").write(json.dumps(log) + "\n")
    print("wrote", out)
