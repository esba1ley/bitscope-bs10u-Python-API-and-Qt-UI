#!/usr/bin/env python3
"""Phase 0 bench contact spike for the BitScope BS10U.

Throwaway diagnostic, not packaged code. Its only jobs are to establish the
device's revision string, to confirm that the echo discipline behaves as the
protocol notes claim, and to leave a verbatim byte transcript behind as the
first protocol test fixture.

Deliberately dependency-light and defensive: every read is deadline-bounded, no
register is written, and nothing is assumed about how much the device will say
in response to anything.

Usage::

    python3 spike/hello_bs10u.py /dev/cu.usbserial-XXXXXXXX -o transcript.txt
"""

import argparse
import sys
import time

import serial
from _port import add_port_arguments, resolve_port

# The FT245RL is a USB FIFO, not a UART, so the line rate is inert. A value is
# still required to open the port.
NOMINAL_BAUD = 115200

# How long to let the device talk before concluding it has finished.
RESET_SETTLE_S = 0.75
REPLY_DEADLINE_S = 2.0
ECHO_DEADLINE_S = 1.0


class Transcript:
    """Records every byte crossing the link, with direction and timing."""

    def __init__(self, path=None):
        self._path = path
        self._events = []
        self._t0 = time.monotonic()

    def log(self, direction, data):
        """Record a non-empty chunk with its direction and elapsed time."""
        if data:
            self._events.append((time.monotonic() - self._t0, direction, bytes(data)))

    def dump(self):
        """Return the transcript as newline-separated text."""
        lines = []
        for dt, direction, data in self._events:
            arrow = "-->" if direction == "tx" else "<--"
            lines.append(f"{dt:8.4f}s {arrow} {data!r}")
        return "\n".join(lines)

    def save(self):
        """Write the transcript to the configured path, if any."""
        if not self._path:
            return
        with open(self._path, "w") as handle:
            handle.write("# BitScope BS10U Phase 0 bench contact transcript\n")
            handle.write("# direction is from the host's point of view\n")
            handle.write(self.dump())
            handle.write("\n")


def read_for(ser, transcript, seconds, stop_when=None):
    """Read until `stop_when(buf)` is true or `seconds` elapse. Never blocks forever."""
    buf = bytearray()
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        chunk = ser.read(max(1, ser.in_waiting))
        if chunk:
            transcript.log("rx", chunk)
            buf += chunk
            if stop_when is not None and stop_when(buf):
                return bytes(buf), True
    return bytes(buf), stop_when is None


def write(ser, transcript, data):
    transcript.log("tx", data)
    ser.write(data)
    ser.flush()


def reset(ser, transcript):
    """Soft-reset the VM with '!' and let it settle.

    Reported behaviour is that the device echoes and the stream ends with '!'.
    This does not enforce that -- it reports what actually happened.
    """
    write(ser, transcript, b"!")
    data, _ = read_for(ser, transcript, RESET_SETTLE_S)
    return data


def query_revision(ser, transcript):
    """Issue '?' and collect the echo plus any CR-terminated replies."""
    write(ser, transcript, b"?")

    echo, echoed = read_for(ser, transcript, ECHO_DEADLINE_S, stop_when=lambda b: len(b) >= 1)

    body, _ = read_for(
        ser,
        transcript,
        REPLY_DEADLINE_S,
        stop_when=lambda b: b.count(b"\r") >= 2,
    )

    replies = [r for r in (echo + body).split(b"\r")]
    return echo, echoed, body, replies


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    add_port_arguments(parser)
    parser.add_argument("-o", "--output", help="write the byte transcript here")
    args = parser.parse_args(argv)
    args.port = resolve_port(parser, args)

    if args.port.startswith("/dev/tty."):
        parser.error(
            "refusing to open a /dev/tty.* node on macOS: it blocks on open "
            "waiting for carrier detect. Use the matching /dev/cu.* node."
        )

    transcript = Transcript(args.output)

    print(f"Opening {args.port} ...")
    ser = serial.Serial(
        args.port,
        baudrate=NOMINAL_BAUD,
        timeout=0.1,
        write_timeout=2.0,
    )

    try:
        stale = ser.read(ser.in_waiting or 0)
        if stale:
            transcript.log("rx", stale)
            print(f"  drained {len(stale)} stale byte(s) before starting: {stale!r}")

        print("\n[1] reset -- writing b'!'")
        reset_data = reset(ser, transcript)
        print(f"    device returned {len(reset_data)} byte(s): {reset_data!r}")
        print(f"    ends with b'!': {reset_data.endswith(b'!')}")

        print("\n[2] revision -- writing b'?'")
        echo, echoed, body, replies = query_revision(ser, transcript)
        print(f"    echo received: {echoed}  bytes={echo!r}")
        print(f"    echo matches command: {echo[:1] == b'?'}")
        print(f"    trailing bytes: {body!r}")
        print(f"    CR-delimited fields: {replies!r}")

        printable = [r for r in replies if r and all(32 <= c < 127 for c in r)]
        print("\n--- RESULT ---")
        print(f"    candidate revision strings: {printable!r}")
        if printable:
            print(f"    most likely revision: {printable[-1].decode('ascii')!r}")
        else:
            print("    no printable reply -- see the transcript")

    finally:
        ser.close()
        transcript.save()
        if args.output:
            print(f"\ntranscript written to {args.output}")
        else:
            print("\n--- transcript ---")
            print(transcript.dump())

    return 0


if __name__ == "__main__":
    sys.exit(main())
