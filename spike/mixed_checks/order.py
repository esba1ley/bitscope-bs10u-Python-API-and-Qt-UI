import sys, json, argparse, datetime

sys.path.insert(0, "spike")
import numpy as np, probe_mixed as pm
from bitscope import SerialLink, Transport, VirtualMachine
from bitscope.capture import capture, capture_logic
from bitscope.generator import stop_waveform
from bitscope.transport import RecordingLink

link = RecordingLink(SerialLink(SerialLink.ports()[0].device))
vm = VirtualMachine(Transport(link))
log = {"probe": "order", "entries": [], "after": []}


def swapped_mixed(ch):
    # CHA carries the 0..3.3 V square (0x59..0x94), CHB the idle Uno line (~0xac+)
    return float(np.median(ch[0])) > 0xA0


try:
    assert pm.safe_to_probe(pm.cmd_state(vm, None, {})) is None
    pm.square(vm, 5000, argparse.Namespace(min_samples=8))
    befores = {
        "analog A": lambda: capture(
            vm, ("A",), period_s=2e-3, nsamples=1000, timeout_s=0.05, awg_running=True
        ),
        "analog B": lambda: capture(
            vm, ("B",), period_s=2e-3, nsamples=1000, timeout_s=0.05, awg_running=True
        ),
        "macro AB": lambda: capture(
            vm, ("A", "B"), period_s=20e-3, nsamples=1000, timeout_s=0.05, awg_running=True
        ),
        "logic": lambda: capture_logic(
            vm, period_s=2e-3, nsamples=1000, timeout_s=0.05, awg_running=True
        ),
        "mixed 1ch": lambda: pm.arm(
            vm,
            mode=pm.MODES["Mixed"][0],
            buffer_mode=pm.MODES["Mixed"][1],
            analog_enable=1,
            ticks=24,
            nsamples=3000,
        ),
    }
    for label, before in befores.items():
        bad = 0
        for trial in range(args_trials := 15):
            before()
            _c, _t, addr = pm.arm(
                vm,
                mode=pm.MODES["MixedChop"][0],
                buffer_mode=pm.MODES["MixedChop"][1],
                analog_enable=3,
                ticks=24,
                nsamples=3000,
            )
            ch, lg = pm.mixed_dumps(vm, "MixedChop", 24, 3000, addr)
            s = swapped_mixed(ch)
            bad += s
            log["entries"].append(
                {
                    "from": label,
                    "swapped": bool(s),
                    "medians": [float(np.median(c)) for c in ch],
                }
            )
        print(f"entry into MixedChop from {label:9s}: swapped {bad}/{args_trials}", flush=True)
    # Does a mixed capture disturb the next dual analog capture? Tell the
    # driver the phase is settled, so it skips its warm-up.
    bad = 0
    for trial in range(20):
        pm.arm(
            vm,
            mode=pm.MODES["MixedChop"][0],
            buffer_mode=pm.MODES["MixedChop"][1],
            analog_enable=3,
            ticks=24,
            nsamples=3000,
        )
        vm.last_analog_channels = 2
        cs = capture(
            vm, ("A", "B"), period_s=2e-3, nsamples=1000, timeout_s=0.05, awg_running=True
        )
        s = float(np.median(cs["A"].samples)) > float(np.median(cs["B"].samples)) and np.median(
            cs["A"].samples
        ) > 0xA0 * 0x101 // (0x101 if cs["A"].sample_width == 1 else 1)
        a, b = np.asarray(cs["A"].samples, float), np.asarray(cs["B"].samples, float)
        s = bool(np.ptp(a) < np.ptp(b))  # A should be the swinging square, B nearly steady
        bad += s
        log["after"].append(
            {
                "swapped": s,
                "ptp": [float(np.ptp(a)), float(np.ptp(b))],
                "mode": cs.plan.mode.trace_mode.name,
            }
        )
    print(
        f"dual capture() right after MixedChop, no warm-up: swapped {bad}/20 ({cs.plan.mode.trace_mode.name})",
        flush=True,
    )
finally:
    stop_waveform(vm)
    link.close()
    out = f"bench/evidence/mixed_probe_order_{datetime.datetime.now():%Y-%m-%dT%H%M%S}.json"
    open(out, "x").write(json.dumps(log) + "\n")
    print("wrote", out)
