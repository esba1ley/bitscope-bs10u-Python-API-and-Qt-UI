"""Choose which attached BitScope a spike opens, without defaulting to any one.

With one unit attached a spike finds it; with two it refuses and lists them, so
nothing silently opens whichever unit enumerated first.
"""

from __future__ import annotations

import argparse

from bitscope.transport import SerialLink


def add_port_arguments(ap: argparse.ArgumentParser) -> None:
    """Add the optional positional ``port`` and the ``--serial`` option to ``ap``."""
    ap.add_argument(
        "port",
        nargs="?",
        default=None,
        help="device node, e.g. /dev/cu.usbserial-<serial>; omit to discover one",
    )
    ap.add_argument("--serial", default=None, help="choose the unit by its FTDI serial")


def resolve_port(ap: argparse.ArgumentParser, args: argparse.Namespace) -> str:
    """Return the device node named by ``port``, ``--serial``, or discovery."""
    if args.port and args.serial:
        ap.error("a port and --serial both choose the unit; give one")
    if args.port:
        return args.port
    found = SerialLink.ports()
    if args.serial:
        for info in found:
            if info.serial_number == args.serial:
                return info.device
        ap.error(f"no BitScope with serial {args.serial!r} found")
    if not found:
        ap.error("no BitScope found; check it is plugged in")
    if len(found) > 1:
        listed = ", ".join(f"{i.device} ({i.serial_number or 'no serial'})" for i in found)
        ap.error(f"{len(found)} BitScopes found: {listed}. Pass a port or --serial")
    return found[0].device
