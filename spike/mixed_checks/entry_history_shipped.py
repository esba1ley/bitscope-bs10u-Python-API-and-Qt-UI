"""The shipped warm-up under entry histories that swap (2026-12-20).

20 trials per (history, mode, variant). Run from the repository root with
spike on PYTHONPATH.
"""

import sys, json, datetime
import numpy as np, probe_dual_warm_up as pd
from bitscope import Scope
from bitscope.capture import capture, capture_logic
from bitscope.generator import Waveform

scope = Scope(serial="BSVXIUHK")
vm = scope.vm
log = []
histories = {
    "logic 0.05 s": lambda: capture_logic(
        vm, period_s=2e-3, nsamples=1000, timeout_s=0.05, awg_running=True
    ),
    "analog A 0.05 s": lambda: capture(
        vm, ("A",), period_s=1e-3, nsamples=1000, timeout_s=0.05, awg_running=True
    ),
}
modes = [
    m
    for m in pd.ALL_MODES
    if m[0] in ("AnalogChop", "AnalogFastChop", "MacroChop", "MixedChop", "MixedShotChop")
]
try:
    scope.generate(5000.0, Waveform.SQUARE, 0.0, 3.3, min_samples=8)
    for hist, before in histories.items():
        for label, kind, period_s, nsamples in modes:
            for variant in ("none", "shipped"):
                bad = 0
                for _ in range(20):
                    before()
                    if variant == "shipped":
                        pd.shipped(vm, kind, period_s, nsamples)
                    a, b = pd.real_capture(vm, kind, period_s, nsamples)
                    bad += int(np.ptp(np.asarray(a, float)) < np.ptp(np.asarray(b, float)))
                log.append(
                    {
                        "history": hist,
                        "mode": label,
                        "variant": variant,
                        "swapped": bad,
                        "trials": 20,
                    }
                )
                print(f"{hist:16s} {label:14s} {variant:8s}: swapped {bad}/20", flush=True)
finally:
    scope.stop_generator()
    scope.close()
    out = (
        f"bench/evidence/dual_warm_up_histories_{datetime.datetime.now():%Y-%m-%dT%H%M%S}.json"
    )
    open(out, "x").write(json.dumps(log) + "\n")
    print("wrote", out)
