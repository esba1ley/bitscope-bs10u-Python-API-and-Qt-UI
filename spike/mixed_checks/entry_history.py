"""Mixed entry swaps: does the logic capture's timeout, or earlier analog work, matter?

20 trials per condition: a logic capture (timeout 0.02 or 0.05 s), then one
MixedChop free-running capture with no warm-up. Run from the repository root.
"""

import sys, json, datetime

sys.path.insert(0, "spike")
import numpy as np, probe_dual_warm_up as pd
from bitscope import Scope
from bitscope.capture import capture, capture_logic
from bitscope.generator import Waveform

scope = Scope(serial="BSVXIUHK")
vm = scope.vm
log = {}


def run(name, logic_timeout, before=None):
    bad = 0
    for _ in range(20):
        if before:
            before()
        capture_logic(
            vm, period_s=2e-3, nsamples=1000, timeout_s=logic_timeout, awg_running=True
        )
        a, b = pd.real_capture(vm, "mixed", 4000 * 24 / 40e6, 4000)
        bad += int(np.ptp(np.asarray(a, float)) < np.ptp(np.asarray(b, float)))
    log[name] = {"swapped": bad, "trials": 20}
    print(f"{name:42s}: swapped {bad}/20", flush=True)


try:
    scope.generate(5000.0, Waveform.SQUARE, 0.0, 3.3, min_samples=8)
    run("logic timeout 0.02", 0.02)
    run("logic timeout 0.05", 0.05)
    run("logic timeout 0.02 again", 0.02)
    one = lambda: capture(
        vm, ("A",), period_s=1e-3, nsamples=1000, timeout_s=0.02, awg_running=True
    )
    run("analog A capture, then logic 0.02", 0.02, one)
finally:
    scope.stop_generator()
    scope.close()
    out = f"bench/evidence/mixed_probe_entry_history_{datetime.datetime.now():%Y-%m-%dT%H%M%S}.json"
    open(out, "x").write(json.dumps(log) + "\n")
    print("wrote", out)
