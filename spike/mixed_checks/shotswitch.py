import sys, json, argparse, datetime

sys.path.insert(0, "spike")
sys.path.insert(0, "bench")
import numpy as np, probe_mixed as pm
from uart_burst import UartBurst
from bitscope import SerialLink, Transport, VirtualMachine
from bitscope.generator import stop_waveform
from bitscope.transport import RecordingLink

link = RecordingLink(SerialLink(SerialLink.ports()[0].device))
vm = VirtualMachine(Transport(link))
uno = UartBurst("/dev/cu.usbmodem313301")


def axis(n, switch, pre, post):
    i = np.arange(n, dtype=float)
    return np.where(i < switch, (i - switch) / pre, (i - switch) / post)


def cross(sig, thr):
    return np.flatnonzero(np.diff((sig >= thr).astype(int)) != 0) + 1


log = []
try:
    assert pm.safe_to_probe(pm.cmd_state(vm, None, {})) is None
    pm.square(vm, 2000, argparse.Namespace(min_samples=8))
    for name, ticks in (
        ("MixedShot", 2),
        ("MixedShot", 4),
        ("MixedShotChop", 4),
        ("MixedShotChop", 5),
    ):
        mode, buf, analog, _ = pm.MODES[name]
        for rep in range(3):
            n, intro = 6000, 3000
            uno.send(115200, "8N1", 0x55, 600, delay_ms=20)
            import time

            time.sleep(0.04)
            cause, ts, addr = pm.arm(
                vm,
                mode=mode,
                buffer_mode=buf,
                analog_enable=0x02 if analog == 1 else 0x03,
                ticks=ticks,
                nsamples=n,
                intro=intro,
                timeout_s=0.2,
                **pm.TRIGGERS["L0"],
            )
            ch, logic = pm.mixed_dumps(vm, name, ticks, n, addr)
            uno.wait_done()
            log.append(
                {
                    "mode": name,
                    "ticks": ticks,
                    "cause": cause.name,
                    "address": addr,
                    "intro": intro,
                    "analog_hex": [c.tobytes().hex() for c in ch],
                    "logic_hex": logic.tobytes().hex(),
                }
            )
            pre, post = 40e6 / 8, 40e6 / ticks
            l = (logic >> 4) & 1
            b = ch[-1].astype(float)
            le = cross(l, 0.5)
            ae = cross(b, (b.min() + b.max()) / 2)
            fits = []
            for sL in (intro,):
                tl = axis(len(l), sL, pre, post)[le]
                best = None
                for sA in np.arange(intro / analog - 8, intro / analog + 12, 0.5):
                    ta = axis(len(b), sA, pre / analog, post / analog)[ae]
                    d = ta[:, None] - tl[None, :]
                    off = d[np.arange(len(ta)), np.abs(d).argmin(axis=1)]
                    bf, af = off[ta < -3e-6], off[ta > 3e-6]
                    if bf.size < 3 or af.size < 3:
                        continue
                    gap = abs(np.median(bf) - np.median(af))
                    if best is None or gap < best[0]:
                        best = (gap, sA, np.median(bf), np.median(af))
                fits.append(best)
            g = fits[0]
            print(
                f"{name:13s} ticks {ticks} {cause.name}: "
                + (
                    "no fit"
                    if g is None
                    else f"analog switch TraceIntro/{analog} {g[1] - intro / analog:+.1f} analog Sa; CHB-L4 before {g[2] * 1e9:+.0f} ns after {g[3] * 1e9:+.0f} ns"
                ),
                flush=True,
            )
finally:
    stop_waveform(vm)
    uno.close()
    link.close()
    out = (
        f"bench/evidence/mixed_probe_shotswitch_{datetime.datetime.now():%Y-%m-%dT%H%M%S}.json"
    )
    open(out, "x").write(json.dumps({"probe": "shotswitch", "runs": log}) + "\n")
    print("wrote", out)
