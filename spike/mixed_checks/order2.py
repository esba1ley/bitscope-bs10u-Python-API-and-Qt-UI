import sys, json, argparse, datetime

sys.path.insert(0, "spike")
import numpy as np, probe_mixed as pm
from bitscope import SerialLink, Transport, VirtualMachine
from bitscope.capture import capture, capture_logic
from bitscope.generator import stop_waveform
from bitscope.transport import RecordingLink

link = RecordingLink(SerialLink(SerialLink.ports()[0].device))
vm = VirtualMachine(Transport(link))
log = {"probe": "order2", "runs": []}
M, B = pm.MODES["MixedChop"][0], pm.MODES["MixedChop"][1]


def mixedchop():
    _c, _t, addr = pm.arm(vm, mode=M, buffer_mode=B, analog_enable=3, ticks=24, nsamples=3000)
    ch, _ = pm.mixed_dumps(vm, "MixedChop", 24, 3000, addr)
    return addr, float(np.median(ch[0])) > 0xA0


try:
    assert pm.safe_to_probe(pm.cmd_state(vm, None, {})) is None
    pm.square(vm, 5000, argparse.Namespace(min_samples=8))
    for label, before in (
        (
            "logic",
            lambda: capture_logic(
                vm, period_s=2e-3, nsamples=1000, timeout_s=0.05, awg_running=True
            ),
        ),
        (
            "analog A",
            lambda: capture(
                vm, ("A",), period_s=2e-3, nsamples=1000, timeout_s=0.05, awg_running=True
            ),
        ),
    ):
        for trial in range(10):
            before()
            seq = [mixedchop() for _ in range(4)]
            log["runs"].append({"from": label, "seq": seq})
            print(
                f"{label:8s}: " + "  ".join(f"{a:5d}{'S' if s else '.'}" for a, s in seq),
                flush=True,
            )
finally:
    stop_waveform(vm)
    link.close()
    out = f"bench/evidence/mixed_probe_order2_{datetime.datetime.now():%Y-%m-%dT%H%M%S}.json"
    open(out, "x").write(json.dumps(log) + "\n")
    print("wrote", out)
