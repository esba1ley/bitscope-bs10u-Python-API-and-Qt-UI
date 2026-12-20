import sys

sys.path.insert(0, "spike")
import numpy as np, probe_mixed as pm, argparse
from bitscope import SerialLink, Transport, VirtualMachine
from bitscope.generator import stop_waveform
from bitscope.transport import RecordingLink

link = RecordingLink(SerialLink(SerialLink.ports()[0].device))
vm = VirtualMachine(Transport(link))
args = argparse.Namespace(min_samples=8)


def glitches(sig):
    r = np.flatnonzero(np.diff(sig.astype(int)) == 1) + 1
    d = np.diff(r)
    return int(np.abs(d - np.median(d)).max()) if d.size else -1


try:
    assert pm.safe_to_probe(pm.cmd_state(vm, None, {})) is None
    for name in ("Mixed", "MixedChop"):
        mode, buf, analog, _ = pm.MODES[name]
        for trial in range(4):
            pm.square(vm, 5000, args)
            cause, ts, addr = pm.arm(
                vm,
                mode=mode,
                buffer_mode=buf,
                analog_enable=1 if analog == 1 else 3,
                ticks=40,
                nsamples=5000,
            )
            end = addr - (addr % 2 if analog == 2 else 0)
            out = []
            N = 4000
            for W in (3072, 6144, 12288):
                a = np.frombuffer(
                    pm.dump(vm, start=(end - N) % W, count=N // analog, dump_chan=0), np.uint8
                )
                l = np.frombuffer(
                    pm.dump(vm, start=(end - N) % W, count=N, dump_chan=128), np.uint8
                )
                out.append(f"W={W}: a {glitches(a >= 0x78)} l {glitches(l & 1)}")
            print(f"{name} addr {addr:5d}: " + " | ".join(out), flush=True)
finally:
    stop_waveform(vm)
    link.close()
