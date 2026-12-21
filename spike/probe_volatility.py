#!/usr/bin/env python3
"""Determine whether VM register state survives a USB power cycle.

``!`` is known not to clear the register file. This settles the remaining
question: whether the registers are volatile RAM that a power cycle restores, or
non-volatile storage that persists.

Run ``--arm``, physically unplug and replug the device, then run ``--check``.

Only inert configuration registers are touched. Nothing here enables the
waveform generator, the clock generators, the comparators or the peripheral pin
select, so no device pin changes state. No EEPROM opcode (``r``/``w``) is issued:
the encoder emits only hex digits and ``@ n z s [``, none of which is ``w``.
"""

import argparse
import sys

from _port import add_port_arguments, resolve_port

from bitscope import SerialLink, Transport, VirtualMachine

#: Distinctive values chosen so a survivor cannot be mistaken for a default.
#: All are pure configuration: sample period, divider, trace window, trigger
#: pattern, dump length. None drives an output.
SENTINELS = {
    "TriggerLogic": 0xA5,
    "TriggerMask": 0x5A,
    "DumpCount": 0x0BAD,
    "TraceIntro": 0xABCD,
    "TraceOutro": 0x5A5A,
    "Timeout": 0x0F0F,
    "ClockScale": 0x1234,
    "ClockTicks": 0xBEEF,
}

#: Values read from a pristine unit at first contact.
KNOWN_IDLE = {"ClockTicks": 20, "ClockScale": 1}


def connect(port):
    """Open a VirtualMachine on ``port`` without resetting it."""
    return VirtualMachine(Transport(SerialLink(port)))


def report(vm, expected, label):
    """Print each sentinel register against an expectation, and tally matches."""
    print(f"\n{label}")
    print(f"  {'register':14s} {'read':>10s} {'expected':>10s}")
    print("  " + "-" * 38)
    matches = 0
    for name, want in expected.items():
        got = int(vm.get_register(name))
        flag = "==" if got == want else "!="
        if got == want:
            matches += 1
        print(f"  {name:14s} {got:>10d} {flag:^4s} {want:<10d}")
    return matches


def main(argv=None):
    """Arm the device with sentinels, or check whether they survived."""
    ap = argparse.ArgumentParser(description=__doc__)
    add_port_arguments(ap)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--arm", action="store_true", help="write sentinel values")
    mode.add_argument("--check", action="store_true", help="read them back")
    args = ap.parse_args(argv)

    vm = connect(resolve_port(ap, args))
    try:
        print(f"revision: {vm.revision()}")

        if args.arm:
            vm.set_registers(**SENTINELS)
            written = report(vm, SENTINELS, "after writing sentinels:")
            if written != len(SENTINELS):
                print("\nFAILED to write all sentinels; do not proceed.")
                return 1
            print("\nAll sentinels written and verified.")
            print("Now UNPLUG the BS10U, plug it back in, and run with --check.")
            return 0

        survived = report(vm, SENTINELS, "after power cycle:")
        total = len(SENTINELS)
        print()
        if survived == 0:
            print("RESULT: no sentinel survived -> registers are VOLATILE.")
            report(vm, KNOWN_IDLE, "and the known idle values are restored:")
        elif survived == total:
            print("RESULT: every sentinel survived -> registers are NON-VOLATILE.")
            print("        Treat all register writes as persistent from here on.")
        else:
            print(f"RESULT: {survived}/{total} survived -> MIXED. Some registers are")
            print("        backed by non-volatile storage. Identify which before")
            print("        writing anything else.")
        return 0
    finally:
        vm.close()


if __name__ == "__main__":
    sys.exit(main())
