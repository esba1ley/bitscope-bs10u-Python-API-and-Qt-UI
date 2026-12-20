import sys, json, argparse, datetime, time

sys.path.insert(0, "spike")
sys.path.insert(0, "bench")
import numpy as np, probe_mixed as pm
from uart_burst import UartBurst
from bitscope import SerialLink, Transport, VirtualMachine
from bitscope.capture import capture_logic
from bitscope.generator import stop_waveform
from bitscope.transport import RecordingLink

link = RecordingLink(SerialLink(SerialLink.ports()[0].device))
vm = VirtualMachine(Transport(link))
uno = UartBurst("/dev/cu.usbmodem313301")
M, B = pm.MODES["MixedChop"][0], pm.MODES["MixedChop"][1]
N, ticks = 3000, 24
rate = 40e6 / ticks


def lag(chb, logic):
    b = chb.astype(float)
    l4 = ((logic >> 4) & 1).astype(float)
    ta = pm.crossings(b, (b.min() + b.max()) / 2, True) * 2 / rate
    tl = pm.crossings(l4, 0.5, True) / rate
    off = pm.pair_offsets(ta, tl, 10e-6)
    return np.median(off) * rate if off.size else None


log = {"probe": "parity", "runs": []}
try:
    assert pm.safe_to_probe(pm.cmd_state(vm, None, {})) is None
    pm.square(vm, 5000, argparse.Namespace(min_samples=8))
    for trial in range(12):
        if trial % 2 == 0:
            capture_logic(
                vm, period_s=2e-3, nsamples=1000, timeout_s=0.05, awg_running=True
            )  # odd next, usually
        uno.send(115200, "8N1", 0x55, 300, delay_ms=20)
        time.sleep(0.03)
        _c, _t, addr = pm.arm(
            vm, mode=M, buffer_mode=B, analog_enable=3, ticks=ticks, nsamples=N, timeout_s=0.02
        )
        res = {}
        for label, end in (("down", addr - addr % 2), ("up", addr + addr % 2)):
            ch = [
                np.frombuffer(
                    pm.dump(vm, start=end - N, count=N // 2, dump_chan=k, ring=pm.SLOT),
                    np.uint8,
                )
                for k in range(2)
            ]
            lg = np.frombuffer(
                pm.dump(vm, start=end - N, count=N, dump_chan=128, ring=pm.SLOT), np.uint8
            )
            cha, chb = (ch[1], ch[0]) if np.median(ch[0]) > 0xA0 else (ch[0], ch[1])
            res[label] = (bool(np.median(ch[0]) > 0xA0), lag(chb, lg))
        uno.wait_done()
        log["runs"].append({"address": addr, "res": res})
        f = (
            lambda r: f"swapped={'Y' if r[0] else 'n'} lag {'n/a' if r[1] is None else f'{r[1]:+.1f}'}"
        )
        print(
            f"address {addr:5d} ({'odd ' if addr % 2 else 'even'}): round down {f(res['down'])} | round up {f(res['up'])}",
            flush=True,
        )
finally:
    stop_waveform(vm)
    uno.close()
    link.close()
    out = f"bench/evidence/mixed_probe_parity_{datetime.datetime.now():%Y-%m-%dT%H%M%S}.json"
    open(out, "x").write(json.dumps(log, default=float) + "\n")
    print("wrote", out)
