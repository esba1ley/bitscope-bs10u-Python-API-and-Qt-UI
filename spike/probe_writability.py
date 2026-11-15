#!/usr/bin/env python3
"""Survey which virtual-machine registers actually accept writes, and how wide.

The register table is inherited from a BS05. This establishes, empirically and
on BS10 silicon, which entries are real read/write storage, which are narrower
than the table claims, and which ignore writes altogether.

Method, per register: save the current value, write ``0x55...``, read back,
write ``0xAA...``, read back, restore. Two complementary bit patterns mean a
register that returns a masked subset reveals its true width rather than
appearing merely broken.

Safety
------
Registers are probed from a strict **allowlist**, not a denylist, so a register
is only touched when there is a positive reason to believe it is inert. Excluded
throughout, with reasons:

``SampleCounter``
    Documented as a counter; a write is meaningless and a read may have side
    effects.
``EepromData``, ``EepromAddress``
    Staging for the ``w`` opcode, which writes non-volatile memory.
``Cmd``, ``Mode``, ``Option``
    The command block. Storing to them is inert on its own, but they are the
    operands a later opcode acts on; leaving stale values there is asking for
    trouble.
``Level``, ``Offset``, ``Rest``
    In the waveform generator's signal path. Could alter a voltage on an output
    pin even with generation disabled.
``KitchenSinkA``, ``KitchenSinkB``
    Contain the comparator and waveform-generator enable bits.
``LogicControl``
    Undocumented; may affect pin direction.
``Rise``/``Fall``/``Control`` (x3)
    Clock generator outputs; these drive pins.
``Map0``..``Map7``
    Peripheral pin select. Misrouting a peripheral output onto an externally
    driven pin causes contention, which can damage a pin permanently. **The only
    genuine electrical hazard in the register map.**
``PrimaryClockN``, ``PrimaryClockM``
    PLL configuration.

Register state is volatile, so the worst case for anything in the allowlist is
recovered by unplugging the device.
"""

import argparse
import sys

from _port import add_port_arguments, resolve_port

from bitscope import REGISTERS, SerialLink, Transport, VirtualMachine
from bitscope.errors import BitScopeError

#: Registers believed inert: pure configuration with no pin or command effect.
ALLOWLIST = [
    "TriggerLogic",
    "TriggerMask",
    "SpockOption",
    "SampleAddress",
    "ClockScale",
    "DumpRepeat",
    "DumpSend",
    "DumpSkip",
    "DumpCount",
    "DumpMode",
    "TraceOption",
    "TraceMode",
    "TraceDelay",
    "TraceIntro",
    "TraceOutro",
    "Timeout",
    "ClockTicks",
    "DumpChan",
    "BufferMode",
    "TriggerIntro",
    "TriggerOutro",
    "StreamIdent",
    "AnalogEnable",
    "DigitalEnable",
    "SnoopEnable",
    "Prelude",
    "StampIdent",
    "TriggerTime",
    "TriggerValue",
    "Size",
    "Index",
    "Address",
    "Clock",
    "Modulo",
    "Mask",
    "Ratio",
    "Mark",
    "Space",
    "ConverterLo",
    "ConverterHi",
    "TriggerLevel",
]


def raw_of(reg, value):
    """Convert a value in the register's units to its raw integer encoding."""
    return int.from_bytes(reg.encode(value), "little")


def value_of(reg, raw):
    """Convert a raw integer encoding to a value in the register's units.

    Interprets the sign per the register's dtype, so a raw bit pattern can be
    written to a signed register without the encoder clamping it away.
    """
    bits = reg.width * 8
    if reg.dtype[0] == "S" and raw & (1 << (bits - 1)):
        raw -= 1 << bits
    fraction = bits - int(reg.dtype[1:].split(".")[0]) if "." in reg.dtype else 0
    return raw / (1 << fraction) if fraction else raw


def probe(vm, name):
    """Write two bit patterns to one register and report what reads back."""
    reg = REGISTERS[name]
    full = (1 << (reg.width * 8)) - 1
    original_value = vm.get_register(name)
    original_raw = raw_of(reg, original_value)

    results = {}
    for pattern in (0x55, 0xAA):
        want = int.from_bytes(bytes([pattern]) * reg.width, "little") & full
        vm.set_registers(**{name: value_of(reg, want)})
        got = raw_of(reg, vm.get_register(name))
        results[want] = got

    vm.set_registers(**{name: original_value})
    restored = raw_of(reg, vm.get_register(name)) == original_raw

    exact = all(want == got for want, got in results.items())
    unchanged = all(got == original_raw for got in results.values())

    if exact:
        verdict, detail = "read/write", f"{reg.width * 8} bits"
    elif unchanged:
        verdict, detail = "read-only", "writes ignored"
    else:
        # A consistent mask across both patterns reveals the true width.
        masks = {got & want for want, got in results.items() if want}
        implied = 0
        for want, got in results.items():
            implied |= got & want
        verdict = "masked"
        detail = f"effective mask 0x{implied:0{reg.width * 2}x}"
        if len(masks) == 1:
            detail += " (consistent)"

    return {
        "register": name,
        "base": reg.base,
        "dtype": reg.dtype,
        "verdict": verdict,
        "detail": detail,
        "original": original_raw,
        "restored": restored,
        "results": results,
    }


def main(argv=None):
    """Probe each allowlisted register and print a classification table."""
    ap = argparse.ArgumentParser(description=__doc__)
    add_port_arguments(ap)
    ap.add_argument("-o", "--output")
    args = ap.parse_args(argv)

    vm = VirtualMachine(Transport(SerialLink(resolve_port(ap, args))))
    rows = []
    try:
        revision = vm.revision()
        print(f"revision: {revision}\nprobing {len(ALLOWLIST)} allowlisted registers\n")
        header = f"  {'register':14s} {'addr':>4s} {'dtype':>7s}  {'verdict':10s} detail"
        print(header)
        print("  " + "-" * 68)
        for name in ALLOWLIST:
            try:
                row = probe(vm, name)
            except BitScopeError as exc:
                print(f"  {name:14s} {'':>4s} {'':>7s}  ERROR      {type(exc).__name__}")
                vm.reset()
                continue
            rows.append(row)
            flag = "" if row["restored"] else "  !! NOT RESTORED"
            print(
                f"  {row['register']:14s} 0x{row['base']:02x} {row['dtype']:>7s}  "
                f"{row['verdict']:10s} {row['detail']}{flag}"
            )
    finally:
        vm.close()

    counts = {}
    for row in rows:
        counts[row["verdict"]] = counts.get(row["verdict"], 0) + 1
    print("\nsummary: " + ", ".join(f"{v} {k}" for k, v in sorted(counts.items())))
    not_restored = [r["register"] for r in rows if not r["restored"]]
    if not_restored:
        print(f"NOT RESTORED: {not_restored} -- power cycle the device")

    if args.output:
        lines = [
            f"# BitScope {revision} -- register writability survey",
            "# Method: write 0x55.., read back; write 0xAA.., read back; restore.",
            "# Allowlist only; see spike/probe_writability.py for exclusions.",
            f"# {'register':14s} {'addr':>4s} {'dtype':>7s}  {'verdict':10s} detail",
        ]
        for row in rows:
            lines.append(
                f"  {row['register']:14s} 0x{row['base']:02x} {row['dtype']:>7s}  "
                f"{row['verdict']:10s} {row['detail']}"
            )
        with open(args.output, "w") as fh:
            fh.write("\n".join(lines) + "\n")
        print(f"written to {args.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
