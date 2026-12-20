import sys, json, argparse, datetime

sys.path.insert(0, "spike")
import numpy as np, probe_mixed as pm
from bitscope import SerialLink, Transport, VirtualMachine
from bitscope.generator import stop_waveform
from bitscope.transport import RecordingLink

link = RecordingLink(SerialLink(SerialLink.ports()[0].device))
vm = VirtualMachine(Transport(link))
log = {"probe": "scale", "runs": []}
try:
    assert pm.safe_to_probe(pm.cmd_state(vm, None, {})) is None
    for name in ("Mixed", "MixedChop"):
        mode, buf, analog, _ = pm.MODES[name]
        for ticks, scale in ((40, 2), (40, 10), (25, 100), (40, 1000)):
            nominal = 40e6 / ticks / scale
            awg = nominal * 10 / 3000
            plan = pm.square(vm, awg, argparse.Namespace(min_samples=8))
            awg = plan.actual_frequency_hz
            cause, _t, addr = pm.arm(
                vm,
                mode=mode,
                buffer_mode=buf,
                analog_enable=1 if analog == 1 else 3,
                ticks=ticks,
                nsamples=3000,
                clock_scale=scale,
                timeout_s=0.05,
            )
            ch, lg = pm.mixed_dumps(vm, name, ticks, 3000, addr)
            a = pm.per_period(pm.rising(ch[0] >= 0x78))
            l = pm.per_period(pm.rising(lg & 1))
            ar = a * awg if a else 0
            lr = l * awg if l else 0
            print(
                f"{name:9s} ticks {ticks} scale {scale:5d}: logic {lr:12.1f} ({nominal:12.1f} nominal) analog/ch {ar:12.1f} ({nominal / analog:12.1f})",
                flush=True,
            )
            log["runs"].append(
                {
                    "mode": name,
                    "ticks": ticks,
                    "scale": scale,
                    "awg_hz": awg,
                    "logic_rate": lr,
                    "analog_rate": ar,
                    "analog_hex": [c.tobytes().hex() for c in ch],
                    "logic_hex": lg.tobytes().hex(),
                }
            )
finally:
    stop_waveform(vm)
    link.close()
    out = f"bench/evidence/mixed_probe_scale_{datetime.datetime.now():%Y-%m-%dT%H%M%S}.json"
    open(out, "x").write(json.dumps(log) + "\n")
    print("wrote", out)
