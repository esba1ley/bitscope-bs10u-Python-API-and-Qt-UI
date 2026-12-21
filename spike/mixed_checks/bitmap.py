import sys

sys.path.insert(0, "spike")
import argparse, probe_mixed as pm
from bitscope import SerialLink, Transport, VirtualMachine
from bitscope.generator import stop_waveform
from bitscope.transport import RecordingLink

link = RecordingLink(SerialLink(SerialLink.ports()[0].device))
vm = VirtualMachine(Transport(link))
try:
    assert pm.safe_to_probe(pm.cmd_state(vm, None, {})) is None
    pm.square(vm, 5000, argparse.Namespace(min_samples=8))
    for name in ("MixedChop", "Mixed"):
        mode, buf, analog, _ = pm.MODES[name]
        for spock, ka in ((0x00, 0x00), (0x01, 0x00), (0x01, 0xC0)):
            row = []
            for level in (1, 0):
                for k in range(8):
                    cause, ts, addr = pm.arm(
                        vm,
                        mode=mode,
                        buffer_mode=buf,
                        analog_enable=3 if analog == 2 else 1,
                        ticks=24,
                        nsamples=2000,
                        trigger_logic=(level << k),
                        trigger_mask=0xFF ^ (1 << k),
                        spock=spock,
                        kitchen_a=ka,
                        trigger_level=0.5,
                        trigger_intro=2,
                        trigger_outro=2,
                        timeout_s=0.05,
                    )
                    row.append("D" if cause.name == "Done" else ".")
            print(
                f"{name:10s} spock 0x{spock:02x} kA 0x{ka:02x}: want-high bits0..7 {''.join(row[:8])}  want-low {''.join(row[8:])}",
                flush=True,
            )
finally:
    stop_waveform(vm)
    link.close()
