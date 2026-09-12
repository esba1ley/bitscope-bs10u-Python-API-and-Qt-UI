#!/usr/bin/env python3
"""Phase 0b: validate the VM register-read path. Strictly read-only.

Confirms the '<addr>@p' addressing idiom and the 'n'+'p' walk used to read
multi-byte registers, and measures how many CR-terminated replies a read
actually produces. No register is written.
"""

import argparse
import sys
import time

import serial

REPLY_DEADLINE_S = 1.5

# name -> (base address, width in bytes) -- a read-only sample of the map
PROBES = [
    ("TraceMode",    0x21, 1),
    ("BufferMode",   0x31, 1),
    ("DumpMode",     0x1e, 1),
    ("KitchenSinkA", 0x7b, 1),
    ("KitchenSinkB", 0x7c, 1),
    ("ClockTicks",   0x2e, 2),
    ("ClockScale",   0x14, 2),
    ("SampleAddress", 0x08, 3),
]


def read_for(ser, log, seconds, stop_when=None):
    buf = bytearray()
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        chunk = ser.read(max(1, ser.in_waiting))
        if chunk:
            log.append(("rx", bytes(chunk)))
            buf += chunk
            if stop_when is not None and stop_when(buf):
                return bytes(buf), True
    return bytes(buf), False


def read_exact(ser, log, count, seconds=1.0):
    """Read exactly `count` bytes. Must not over-read: anything beyond the echo
    belongs to the reply stream and swallowing it loses the reply."""
    buf = bytearray()
    deadline = time.monotonic() + seconds
    while len(buf) < count and time.monotonic() < deadline:
        chunk = ser.read(count - len(buf))
        if chunk:
            log.append(("rx", bytes(chunk)))
            buf += chunk
    return bytes(buf)


def issue(ser, log, cmd):
    """Write a command and consume exactly len(cmd) echo bytes."""
    log.append(("tx", cmd))
    ser.write(cmd)
    ser.flush()
    echo = read_exact(ser, log, len(cmd))
    return echo, (echo == cmd)


def read_replies(ser, log, count):
    body, _ = read_for(
        ser, log, REPLY_DEADLINE_S, stop_when=lambda b: b.count(b"\r") >= count
    )
    return body.split(b"\r")[:count]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("port")
    ap.add_argument("-o", "--output")
    args = ap.parse_args(argv)

    log = []
    ser = serial.Serial(args.port, baudrate=115200, timeout=0.1, write_timeout=2.0)
    try:
        ser.write(b"!")
        log.append(("tx", b"!"))
        read_for(ser, log, 0.5)

        print(f"{'register':14s} {'addr':>5s} {'w':>2s}  {'echo':>5s}  replies")
        print("-" * 72)
        for name, base, width in PROBES:
            values = []
            echo, echo_ok = issue(ser, log, f"{base:02x}@p".encode())
            replies = read_replies(ser, log, 2)
            values.append(replies)
            for _ in range(width - 1):
                issue(ser, log, b"np")
                values.append(read_replies(ser, log, 2))
            octets = []
            for grp in values:
                hexfield = grp[1] if len(grp) > 1 else b""
                octets.append(int(hexfield, 16) if hexfield else None)
            if all(o is not None for o in octets):
                le = sum(o << (8 * i) for i, o in enumerate(octets))
                decoded = f"0x{le:0{2 * width}x} = {le}"
            else:
                decoded = "INCOMPLETE"
            raw = " ".join("--" if o is None else f"{o:02x}" for o in octets)
            print(f"{name:14s} 0x{base:02x}  {width:2d}  {str(echo_ok):>5s}  "
                  f"[{raw}]  {decoded}")
    finally:
        ser.close()
        if args.output:
            with open(args.output, "w") as fh:
                fh.write("# BitScope BS10U Phase 0b register-read probe (read-only)\n")
                for direction, data in log:
                    fh.write(f"{'-->' if direction == 'tx' else '<--'} {data!r}\n")
            print(f"\ntranscript written to {args.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
