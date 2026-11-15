r"""Serial transport for the BitScope virtual machine.

This layer owns two things and knows nothing about registers: the **echo
discipline** and the **reply framing**. Keeping that seam clean is what lets the
whole protocol stack be tested with no instrument attached.

Echo discipline
---------------
The device echoes every byte written to it. After issuing a command you must
consume exactly ``len(command)`` bytes and compare them to what was sent.

**Consume the echo with an exact-length read.** The reply follows the echo with
no gap, so a "read at least N bytes" loop will happily return echo tail and reply
together, silently swallowing the reply. The symptom -- a correct command that
appears to return nothing -- points nowhere near the cause. See
``.claude/JOURNAL.md`` C-5.

Reply framing
-------------
Replies are ``\r``-delimited. Confirmed on hardware, a reply arrives as
``\r<payload>\r``, so splitting the post-echo stream on ``\r`` yields an empty
first field and the payload second. :meth:`Transport.read_replies` stays faithful
to the raw framing; :meth:`Transport.read_payload` applies the convention.
"""

from __future__ import annotations

import os
import pathlib
import time
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from typing import Protocol

from bitscope.errors import (
    EchoMismatchError,
    ReplyTimeoutError,
    ResetFailedError,
    UnsafeCommandError,
)

#: The FT245RL is a USB FIFO, not a UART, so the line rate is inert. A value is
#: still required to open the port.
NOMINAL_BAUD = 115200

#: Opcodes that write non-volatile memory. ``w`` commits ``EepromData`` to the
#: address held in ``EepromAddress``; both survive a reset, so a stray ``w``
#: writes stale data to a stale address, irreversibly. Guarded rather than
#: removed, so a deliberate investigation can still opt in.
DESTRUCTIVE_OPCODES = frozenset(b"w")

#: USB identifiers of the FTDI bridge, shared across the BitScope range.
USB_VID = 0x0403
USB_PID = 0x6001


class Link(Protocol):
    """A raw byte pipe to the device."""

    def write(self, data: bytes) -> None:
        """Write all of ``data``."""

    def read(self, size: int) -> bytes:
        """Read up to ``size`` bytes, returning ``b''`` if none arrive promptly.

        Implementations are expected to **block up to their own timeout** rather
        than returning instantly. The deadline loops above are paced by this; a
        link that returns ``b''`` immediately turns them into busy-waits.
        """

    def close(self) -> None:
        """Release the underlying resource."""

    @property
    def in_waiting(self) -> int:
        """Bytes readable right now without blocking.

        Lets a caller size a read to what has actually arrived. Asking for more
        than that makes :meth:`read` wait out its whole timeout for bytes that
        are not coming --- which cost this driver a factor of seven in capture
        rate before it was measured.
        """
        return 0


@dataclass(frozen=True)
class PortInfo:
    """A discovered BitScope serial port.

    Attributes
    ----------
    device : str
        Device node, e.g. ``/dev/cu.usbserial-<serial>``.
    serial_number : str or None
        USB serial number, or ``None`` if the platform does not report one.
    manufacturer, product, description : str or None
        USB descriptor strings, where the platform reports them.
    """

    device: str
    serial_number: str | None
    manufacturer: str | None
    product: str | None
    description: str | None


class SerialLink:
    """A :class:`~bitscope.transport.Link` backed by a serial port.

    Parameters
    ----------
    port : str
        Device node, e.g. ``/dev/cu.usbserial-BSVXIUHK``.
    timeout : float
        Per-read timeout in seconds.
    """

    def __init__(self, port: str, timeout: float = 0.1):
        import serial  # imported lazily so the protocol layer is testable without it

        if port.startswith("/dev/tty."):
            raise ValueError(
                f"refusing to open {port}: on macOS a /dev/tty.* node blocks on open "
                "waiting for carrier detect and will hang a capture. Use /dev/cu.*"
            )
        # Look the serial up before opening, so a failure cannot leak an open port.
        self.serial_number: str | None = self._lookup_serial(port)
        self._serial = serial.Serial(
            port, baudrate=NOMINAL_BAUD, timeout=timeout, write_timeout=2.0
        )
        self.port = port

    @staticmethod
    def _lookup_serial(port: str) -> str | None:
        """Return the USB serial of the enumerated port ``port``, or ``None``."""
        from serial.tools import list_ports

        try:
            want = os.path.realpath(port)
            for p in list_ports.comports():
                if os.path.realpath(p.device) == want:
                    return p.serial_number
        except Exception:  # noqa: BLE001
            # Deliberately broad: the serial is optional metadata, and pyserial's
            # enumeration can raise nearly anything (e.g. TypeError when a Linux
            # sysfs attribute vanishes mid-scan). It must never stop a port opening.
            return None
        return None

    @staticmethod
    def ports() -> list[PortInfo]:
        """Return the BitScope serial ports, with their USB descriptors.

        A port matches on VID:PID ``0403:6001`` and is not a ``/dev/tty.*``
        node. Because that VID:PID is FTDI's generic one (an Arduino clone or
        any FTDI cable shares it), a port is also excluded when its manufacturer
        string is present and does not contain ``METACHIP`` (case-insensitive).
        An absent manufacturer string keeps the port, so a BitScope is never
        hidden on a platform that does not report it.
        """
        from serial.tools import list_ports

        found = []
        for p in list_ports.comports():
            if p.vid != USB_VID or p.pid != USB_PID or p.device.startswith("/dev/tty."):
                continue
            if p.manufacturer and "METACHIP" not in p.manufacturer.upper():
                continue
            found.append(
                PortInfo(p.device, p.serial_number, p.manufacturer, p.product, p.description)
            )
        return found

    @staticmethod
    def discover() -> list[str]:
        """Return device nodes of the BitScope ports; see :meth:`ports`."""
        return [p.device for p in SerialLink.ports()]

    def write(self, data: bytes) -> None:
        """Write all of ``data`` to the port and flush it.

        Parameters
        ----------
        data : bytes
            Bytes to transmit.
        """
        self._serial.write(data)
        self._serial.flush()

    def read(self, size: int) -> bytes:
        """Read up to ``size`` bytes, blocking up to the port's timeout.

        Parameters
        ----------
        size : int
            Maximum number of bytes to return.

        Returns
        -------
        bytes
            Between zero and ``size`` bytes.
        """
        return self._serial.read(size)

    def close(self) -> None:
        """Close the serial port."""
        self._serial.close()

    @property
    def in_waiting(self) -> int:
        """Bytes sitting in the driver's receive buffer."""
        return int(self._serial.in_waiting)


class FakeLink:
    r"""A scripted :class:`~bitscope.transport.Link` that replays a recorded exchange.

    The script is a sequence of ``(expected_write, response_chunks)`` pairs. The
    chunk boundaries matter: real reads arrive fragmented, and reproducing that
    fragmentation is what keeps the echo-consuming code honest. A response split
    as ``[b"2", b"1@p\r00\r"]`` reproduces exactly the fragmentation observed on
    hardware that provoked the C-5 over-read bug.

    Parameters
    ----------
    script : iterable
        Pairs of ``(expected_write, response_chunks)``: the bytes the code under
        test is expected to write, and the list of chunks to return for it.
    serial_number : str or None
        USB serial the link reports, as a real link would.
    """

    def __init__(
        self,
        script: Iterable[tuple[bytes, Sequence[bytes]]],
        serial_number: str | None = None,
    ):
        self.serial_number = serial_number
        self._script = list(script)
        self._step = 0
        self._chunks: list[bytes] = []
        self.writes: list[bytes] = []
        self.closed = False

    def write(self, data: bytes) -> None:
        """Record a write and queue the scripted response for it.

        Parameters
        ----------
        data : bytes
            Bytes the code under test is transmitting.

        Raises
        ------
        AssertionError
            If the write is unscripted or does not match the expected bytes.
        """
        self.writes.append(bytes(data))
        if self._step >= len(self._script):
            raise AssertionError(f"unscripted write {data!r}")
        expected, chunks = self._script[self._step]
        if bytes(data) != expected:
            raise AssertionError(f"expected write {expected!r}, got {bytes(data)!r}")
        self._step += 1
        self._chunks.extend(bytes(c) for c in chunks)

    def read(self, size: int) -> bytes:
        """Return up to ``size`` bytes, never crossing a chunk boundary.

        Preserving the recorded chunk boundaries is the point of this class: it
        is what exercises the exact-length echo read.

        Parameters
        ----------
        size : int
            Maximum number of bytes to return.

        Returns
        -------
        bytes
            Bytes from the head of the queued response, or ``b""`` if drained.
        """
        if not self._chunks:
            return b""
        head = self._chunks[0]
        if len(head) <= size:
            return self._chunks.pop(0)
        self._chunks[0] = head[size:]
        return head[:size]

    def close(self) -> None:
        """Mark the link closed."""
        self.closed = True

    @property
    def in_waiting(self) -> int:
        """Bytes queued in the scripted response."""
        return sum(len(chunk) for chunk in self._chunks)

    @property
    def exhausted(self) -> bool:
        """True when every scripted step has been consumed."""
        return self._step == len(self._script) and not self._chunks


class RecordingLink:
    """Wrap another link and record every byte in both directions.

    Useful for two things: capturing a replay fixture from a live session, and
    diagnosing a device whose protocol is only partly documented. The recorded
    transcript can be written in the same format the Phase 0 spikes produced, so
    it is directly consumable as a test script.

    Parameters
    ----------
    inner : Link
        The link to wrap.
    """

    def __init__(self, inner: Link):
        self._inner = inner
        self.serial_number = getattr(inner, "serial_number", None)
        self.transcript: list[tuple[str, bytes]] = []

    def write(self, data: bytes) -> None:
        """Record and forward a write.

        Parameters
        ----------
        data : bytes
            Bytes to transmit.
        """
        self.transcript.append(("tx", bytes(data)))
        self._inner.write(data)

    def read(self, size: int) -> bytes:
        """Forward a read and record whatever came back.

        Parameters
        ----------
        size : int
            Maximum number of bytes to return.

        Returns
        -------
        bytes
            Whatever the wrapped link returned.
        """
        chunk = self._inner.read(size)
        if chunk:
            self.transcript.append(("rx", bytes(chunk)))
        return chunk

    def close(self) -> None:
        """Close the wrapped link."""
        self._inner.close()

    @property
    def in_waiting(self) -> int:
        """Bytes readable from the wrapped link."""
        return self._inner.in_waiting

    def save(self, path, header: str = "") -> None:
        r"""Write the transcript in the spike format, replayable by the tests.

        Parameters
        ----------
        path : str or pathlib.Path
            Destination file.
        header : str, optional
            Comment line written at the top of the file.
        """
        lines = [f"# {header}"] if header else []
        lines += [
            f"{'-->' if direction == 'tx' else '<--'} {data!r}"
            for direction, data in self.transcript
        ]
        pathlib.Path(path).write_text("\n".join(lines) + "\n")


class Transport:
    """Echo-verified, reply-framed access to the virtual machine.

    Parameters
    ----------
    link : Link
        The underlying byte pipe.
    echo_timeout, reply_timeout, reset_settle : float
        Deadlines in seconds. Every read is bounded; none can block forever.
    clock : callable
        Monotonic time source, injectable for testing.
    allow_destructive : bool
        Permit opcodes that write non-volatile memory. Off by default; see
        :data:`DESTRUCTIVE_OPCODES`.
    """

    def __init__(
        self,
        link: Link,
        echo_timeout: float = 1.0,
        reply_timeout: float = 2.0,
        reset_settle: float = 0.75,
        clock: Callable[[], float] = time.monotonic,
        allow_destructive: bool = False,
    ):
        self._link = link
        self._allow_destructive = allow_destructive
        self._echo_timeout = echo_timeout
        self._reply_timeout = reply_timeout
        self._reset_settle = reset_settle
        self._clock = clock
        self._buffer = bytearray()

    @property
    def serial_number(self) -> str | None:
        """USB serial of the underlying link, or ``None`` if it has none."""
        return getattr(self._link, "serial_number", None)

    # -- raw reads ---------------------------------------------------------

    def _read_exact(self, count: int, timeout: float) -> bytes:
        """Read exactly ``count`` bytes, never more.

        Reading more than asked for would consume the reply that follows an echo.
        """
        out = bytearray()
        if self._buffer:
            take = min(count, len(self._buffer))
            out += self._buffer[:take]
            del self._buffer[:take]
        deadline = self._clock() + timeout
        while len(out) < count and self._clock() < deadline:
            chunk = self._link.read(count - len(out))
            if chunk:
                out += chunk
        return bytes(out)

    # -- protocol ----------------------------------------------------------

    def issue(self, command: bytes | str) -> None:
        """Write a command and verify its echo.

        Raises
        ------
        EchoMismatchError
            If the echo differs from what was sent. The link has lost framing;
            recover with :meth:`reset`.
        UnsafeCommandError
            If the command contains a non-volatile write opcode and
            ``allow_destructive`` is not set.
        """
        if isinstance(command, str):
            command = command.encode("ascii")
        if not self._allow_destructive:
            unsafe = sorted(set(command) & DESTRUCTIVE_OPCODES)
            if unsafe:
                names = ", ".join(repr(chr(byte)) for byte in unsafe)
                raise UnsafeCommandError(
                    f"refusing to issue {command!r}: contains non-volatile write "
                    f"opcode(s) {names}. Pass allow_destructive=True if deliberate."
                )
        self._link.write(command)
        echo = self._read_exact(len(command), self._echo_timeout)
        if echo != command:
            raise EchoMismatchError(command, echo)

    def read_replies(self, count: int) -> list[bytes]:
        r"""Read ``count`` ``\r``-terminated fields, faithful to the raw framing.

        The first field of a device reply is normally empty -- see the module
        docstring. Any bytes past the last terminator are retained for the next
        call rather than discarded.
        """
        replies: list[bytes] = []
        deadline = self._clock() + self._reply_timeout
        while len(replies) < count:
            index = self._buffer.find(b"\r")
            if index >= 0:
                replies.append(bytes(self._buffer[:index]))
                del self._buffer[: index + 1]
                continue
            if self._clock() >= deadline:
                raise ReplyTimeoutError(
                    f"wanted {count} repl{'y' if count == 1 else 'ies'}, "
                    f"got {len(replies)}; buffered {bytes(self._buffer)!r}"
                )
            # Read only what has arrived. Asking for a fixed 64 bytes makes the
            # link wait out its entire timeout for bytes that will never come:
            # measured at 112 ms per exchange against a 100 ms timeout, versus
            # a 16 ms floor set by the FTDI latency timer.
            self._buffer += self._link.read(max(1, self._link.in_waiting))
        return replies

    def read_payload(self) -> bytes:
        r"""Read one reply payload, applying the ``\r<payload>\r`` convention.

        Raises
        ------
        ReplyTimeoutError
            If the device does not produce two fields within the deadline.
        """
        leading, payload = self.read_replies(2)
        if leading:
            raise ReplyTimeoutError(
                f"expected an empty leading field, got {leading!r} before {payload!r}"
            )
        return payload

    def read_bytes(self, count: int, timeout: float | None = None) -> bytes:
        r"""Read exactly ``count`` raw bytes, bypassing reply framing.

        Sample dumps are binary and are **not** ``\r``-delimited, so they must
        not go through :meth:`read_replies`. Any bytes already buffered are
        consumed first.

        Parameters
        ----------
        count : int
            Number of bytes to read.
        timeout : float, optional
            Deadline in seconds; defaults to the reply timeout.

        Returns
        -------
        bytes
            Exactly ``count`` bytes.

        Raises
        ------
        ReplyTimeoutError
            If fewer than ``count`` bytes arrive before the deadline.
        """
        data = self._read_exact(count, self._reply_timeout if timeout is None else timeout)
        if len(data) != count:
            raise ReplyTimeoutError(f"wanted {count} raw byte(s), got {len(data)}")
        return data

    def reset(self) -> None:
        r"""Resynchronise the command interpreter and discard buffered input.

        Writes ``!`` and lets the device settle; the stream ends with ``!``.

        **This does not clear the register file.** Confirmed on hardware: a
        register written to a non-default value still reads that value after
        ``!``, after a one-second settle, and after a second ``!``. Use this to
        recover framing after an :class:`~bitscope.errors.EchoMismatchError`,
        not to obtain a known device state.
        """
        self._buffer.clear()
        self._link.write(b"!")
        seen = bytearray()
        deadline = self._clock() + self._reset_settle
        while not seen.endswith(b"!") and self._clock() < deadline:
            chunk = self._link.read(64)
            if chunk:
                seen += chunk
        if not seen.endswith(b"!"):
            raise ResetFailedError(f"reset not acknowledged; device returned {bytes(seen)!r}")

    def close(self) -> None:
        """Close the underlying link."""
        self._link.close()

    def __enter__(self) -> Transport:
        """Enter a context that closes the link on exit.

        Returns
        -------
        Transport
            This transport.
        """
        return self

    def __exit__(self, *exc_info: object) -> None:
        """Close the link on leaving the context."""
        self.close()
