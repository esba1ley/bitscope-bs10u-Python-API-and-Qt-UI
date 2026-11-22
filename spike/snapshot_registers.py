#!/usr/bin/env python3
"""Record the power-on value of every virtual-machine register.

Strictly read-only. Meaningful **only on a freshly power-cycled device**: ``!``
does not clear the register file, so once anything has been written the pristine
state is unrecoverable without unplugging.

Usage::

    python3 spike/snapshot_registers.py -o tests/fixtures/power_on_registers.txt
"""

import argparse
import sys

from _port import add_port_arguments, resolve_port

from bitscope import REGISTERS, SerialLink, Transport, VirtualMachine
from bitscope.errors import BitScopeError


def main(argv=None):
    """Read every register and write a sorted table of power-on values."""
    ap = argparse.ArgumentParser(description=__doc__)
    add_port_arguments(ap)
    ap.add_argument("-o", "--output")
    args = ap.parse_args(argv)

    vm = VirtualMachine(Transport(SerialLink(resolve_port(ap, args))))
    rows = []
    try:
        revision = vm.revision()
        print(f"revision: {revision}")
        for name in sorted(REGISTERS, key=lambda n: REGISTERS[n].base):
            reg = REGISTERS[name]
            try:
                value = vm.get_register(name)
            except BitScopeError as exc:
                rows.append((reg.base, name, reg.dtype, None, type(exc).__name__))
                vm.reset()
                continue
            rows.append((reg.base, name, reg.dtype, value, ""))
    finally:
        vm.close()

    width = max(len(r[1]) for r in rows)
    lines = [
        f"# BitScope {revision} -- power-on register values",
        "# Read immediately after a USB power cycle, before any write.",
        "# Registers are volatile: '!' does not clear them, a power cycle does.",
        f"# {'addr':>4s}  {'register':{width}s}  {'dtype':>7s}  value",
    ]
    for base, name, dtype, value, err in rows:
        shown = err if err else (f"{value:g}" if isinstance(value, float) else str(value))
        lines.append(f"  0x{base:02x}  {name:{width}s}  {dtype:>7s}  {shown}")

    text = "\n".join(lines) + "\n"
    print(text)
    if args.output:
        with open(args.output, "w") as fh:
            fh.write(text)
        print(f"written to {args.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
