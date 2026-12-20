#!/usr/bin/env python3
"""Drive the Uno UART burst fixture (``bench/arduino/uart_burst``).

The sketch sends a counting byte pattern on its TX pin at a chosen baud and
framing, on command. The hardware tests import :class:`UartBurst`; run this
file directly to send one burst by hand.

Opening the port resets the Uno, so :class:`UartBurst` waits for the sketch's
banner first, and refuses a Uno running anything else --- notably
``reference_clock``, which shares this board.
"""

from __future__ import annotations

import argparse
import time

import serial

BANNER = "BITSCOPE-UART v1"
COMMAND_BAUD = 115200
CONFIGS = ("8N1", "8E1", "8N2")
#: Limits the sketch enforces too. Below ~245 baud the Uno's 12-bit baud
#: divisor overflows; count is a 16-bit int on the AVR; a negative delay
#: would wrap to ~49 days in delay(unsigned long).
BAUD_RANGE = (300, 1_000_000)
MAX_COUNT = 4096
MAX_DELAY_MS = 60_000
UPLOAD = (
    "arduino-cli compile -b arduino:avr:uno bench/arduino/uart_burst && "
    "arduino-cli upload -p {port} -b arduino:avr:uno bench/arduino/uart_burst"
)


class UartBurst:
    """The fixture over its USB port.

    Parameters
    ----------
    port : str
        The Uno's serial port, e.g. ``/dev/cu.usbmodem313301``.
    banner_timeout_s : float
        How long to wait for the banner after the reset that opening causes.

    Raises
    ------
    RuntimeError
        If the banner does not arrive, naming the command that uploads the
        sketch.
    """

    def __init__(self, port: str, *, banner_timeout_s: float = 3.0):
        self.port = port
        self._serial = serial.Serial(port, COMMAND_BAUD, timeout=0.1)
        seen = []
        deadline = time.monotonic() + banner_timeout_s
        while time.monotonic() < deadline:
            line = self._readline()
            if line:
                seen.append(line)
            if line == BANNER:
                return
        self._serial.close()
        raise RuntimeError(
            f"no {BANNER!r} banner from {port} within {banner_timeout_s} s (saw "
            f"{seen[-3:]!r}); is the UART fixture uploaded? {UPLOAD.format(port=port)}"
        )

    def _readline(self) -> str:
        return self._serial.readline().decode("ascii", errors="replace").strip()

    def send(self, baud: int, config: str, first: int, count: int, delay_ms: int = 300) -> None:
        """Command a burst and return once the sketch acknowledges it.

        The bytes go out ``delay_ms`` after this returns: arm the capture in
        that window. Call :meth:`wait_done` afterwards.
        """
        if config not in CONFIGS:
            raise ValueError(f"config must be one of {CONFIGS}; got {config!r}")
        if not BAUD_RANGE[0] <= baud <= BAUD_RANGE[1]:
            raise ValueError(f"baud must be {BAUD_RANGE[0]} to {BAUD_RANGE[1]}; got {baud}")
        if not 0 <= first <= 255:
            raise ValueError(f"first must be a byte, 0 to 255; got {first}")
        if not 0 <= count <= MAX_COUNT:
            raise ValueError(f"count must be 0 to {MAX_COUNT}; got {count}")
        if not 0 <= delay_ms <= MAX_DELAY_MS:
            raise ValueError(f"delay_ms must be 0 to {MAX_DELAY_MS}; got {delay_ms}")
        self._serial.reset_input_buffer()
        self._serial.write(f"SEND {baud} {config} {first} {count} {delay_ms}\n".encode())
        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline:
            line = self._readline()
            # Bytes of a burst still in flight can land just before the reply.
            if line.endswith("OK"):
                return
            if line.endswith("ERR"):
                raise RuntimeError(f"the fixture rejected SEND {baud} {config}")
        raise RuntimeError("no OK from the fixture within 2 s")

    def wait_done(self, timeout_s: float = 5.0) -> None:
        """Discard the burst's echo at the wrong baud until ``DONE`` arrives."""
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            if self._readline().endswith("DONE"):
                return
        raise RuntimeError(f"no DONE from the fixture within {timeout_s} s")

    def close(self) -> None:
        """Close the port."""
        self._serial.close()


def main(argv=None):
    """Send one burst by hand."""
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--port", required=True)
    ap.add_argument("--baud", type=int, default=115200)
    ap.add_argument("--config", choices=CONFIGS, default="8N1")
    ap.add_argument("--first", type=int, default=0x41)
    ap.add_argument("--count", type=int, default=26)
    ap.add_argument("--delay-ms", type=int, default=300)
    args = ap.parse_args(argv)
    fixture = UartBurst(args.port)
    try:
        fixture.send(args.baud, args.config, args.first, args.count, args.delay_ms)
        fixture.wait_done()
        print("sent")
    finally:
        fixture.close()


if __name__ == "__main__":
    main()
