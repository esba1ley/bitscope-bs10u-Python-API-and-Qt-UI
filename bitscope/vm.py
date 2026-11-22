"""The BitScope virtual machine: opcode encoding and register access.

The device runs a small accumulator machine driven by ASCII opcodes. Two pieces
of state matter: a **data register** and an **address pointer**.

=======  ====================================================================
Opcode   Effect
=======  ====================================================================
``!``    Resynchronise the interpreter. Does *not* clear registers.
``hh``   Load the data register with the literal byte ``0xhh``.
``[``    Load the data register with zero. Shorthand for ``00``.
``@``    Copy the data register into the address pointer.
``n``    Increment the address pointer.
``s``    Store the data register at the address pointer.
``z``    Store the data register at the address pointer, then increment it.
``p``    Transmit the byte at the address pointer as a reply.
``?``    Transmit the firmware revision as a reply.
=======  ====================================================================

Confirmed against a BS10U reporting ``BS001003``: ``21@p`` reads address 0x21,
``np`` walks to the next byte, and multi-byte registers are little-endian.

The encoder in :func:`encode_writes` is written for this project. The register
table it operates on is derived data -- see :mod:`bitscope.registers`.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path
from types import MappingProxyType

from bitscope.models import DeviceModel, identify
from bitscope.registers import REGISTERS, Register, register
from bitscope.transport import Transport
from bitscope.units import UnitsFile, load_units, resolve_model

#: Beyond this many steps, re-seeding the address pointer with ``<addr>@`` (three
#: characters) is no longer than walking it with ``n``. Matching upstream's
#: threshold keeps encoder output comparable with recorded transcripts.
MAX_POINTER_WALK = 3


def _address_bytes(values: Mapping[str, float]) -> list[tuple[int, int]]:
    """Expand register writes into ``(address, byte)`` pairs, ordered by address."""
    pairs: list[tuple[int, int]] = []
    for name in sorted(values, key=lambda n: register(n).base):
        reg = register(name)
        for offset, byte in enumerate(reg.encode(values[name])):
            pairs.append((reg.base + offset, byte))
    return pairs


def encode_writes(values: Mapping[str, float]) -> bytes:
    """Compile a set of register writes into a single command string.

    Emits the shortest reasonable opcode sequence: the address pointer is seeded
    once and then walked, and a value is emitted only when it differs from what
    the data register already holds.

    Parameters
    ----------
    values : mapping of str to float
        Register names to values, in each register's own units.

    Returns
    -------
    bytes
        A complete command, terminated by ``s``. Empty input yields ``b""``.

    Examples
    --------
    >>> encode_writes({"ClockTicks": 20})
    b'2e@14z[s'
    """
    pairs = _address_bytes(values)
    if not pairs:
        return b""

    parts: list[str] = []
    data_register: int | None = None
    address_pointer: int | None = None

    for index, (address, byte) in enumerate(pairs):
        if index:
            # Store the byte staged by the previous iteration and step forward.
            parts.append("z")
            address_pointer += 1  # type: ignore[operator]

        if address_pointer is None or address > address_pointer + MAX_POINTER_WALK:
            parts.append(f"{address:02x}@")
            # '@' consumes the data register, which still holds the address.
            data_register = address_pointer = address
        else:
            parts.append("n" * (address - address_pointer))
            address_pointer = address

        if byte != data_register:
            parts.append("[" if byte == 0 else f"{byte:02x}")
            data_register = byte

    parts.append("s")
    return "".join(parts).encode("ascii")


def encode_read(reg: Register) -> list[bytes]:
    """Compile the command sequence that reads every byte of ``reg``.

    Returns
    -------
    list of bytes
        One command per byte: an absolute seek for the first, ``np`` thereafter.
        Each produces one reply payload.
    """
    commands = [f"{reg.base:02x}@p".encode("ascii")]
    commands += [b"np"] * (reg.width - 1)
    return commands


class VirtualMachine:
    """Register-level access to the device.

    Parameters
    ----------
    transport : Transport
        An echo-verified, reply-framed transport.
    units_path : pathlib.Path or None, optional
        The units file :meth:`model` reads when the link reports a serial.
        ``None`` uses :func:`bitscope.units.default_units_path`.
    """

    def __init__(self, transport: Transport, *, units_path: Path | None = None):
        self._transport = transport
        self._units_path = units_path
        #: The attached unit's resolved model, or None until :meth:`model`
        #: first runs. Device identity does not change within a session, so it
        #: is resolved once and kept; :meth:`reset` does not clear it, since
        #: ``!`` does not change which unit is attached.
        self._model: DeviceModel | None = None
        self._batch: dict[str, float] | None = None
        #: Analog channel count used by the most recent capture on this device,
        #: or None if none has run. Read and written by
        #: :func:`bitscope.capture.capture`, which needs it to detect entry
        #: into dual-channel mode -- see that function's notes on the
        #: interleave quirk. Device state, so it lives with the device session.
        self.last_analog_channels: int | None = None

    # -- lifecycle ---------------------------------------------------------

    def reset(self) -> None:
        """Resynchronise the command interpreter.

        Does **not** restore registers to their power-on values -- see
        :meth:`bitscope.transport.Transport.reset`. To get a known state, write
        the registers you care about explicitly.
        """
        self._transport.reset()

    def revision(self) -> str:
        """Return the firmware revision string, e.g. ``'BS001003'``.

        The format is ``BS`` followed by a four-digit model and a two-digit
        revision, so ``BS001003`` is model 0010 revision 03.
        """
        self._transport.issue(b"?")
        return self._transport.read_payload().decode("ascii")

    def model(self, refresh: bool = False) -> DeviceModel:
        """Identify the attached unit and return its constants.

        The revision, the link's FTDI serial and the units file are resolved
        once and cached. The units file is read only when the link reports a
        serial. An unrecognised revision yields a model whose constants are
        all unknown rather than raising, so the device stays usable at the
        register level.

        Parameters
        ----------
        refresh : bool, optional
            Re-identify the device and re-read the units file, discarding the
            cache.

        Returns
        -------
        DeviceModel
            Constants for the attached unit, each with its provenance.
        """
        if self._model is not None and not refresh:
            return self._model
        base = identify(self.revision())
        serial = self._transport.serial_number
        if serial is None:
            units = UnitsFile(Path(), MappingProxyType({}))
        else:
            units = load_units(self._units_path)
        self._model = resolve_model(base, serial, units)
        return self._model

    def close(self) -> None:
        """Close the underlying transport."""
        self._transport.close()

    # -- opcodes -----------------------------------------------------------

    def capture_spock_registers(self) -> None:
        """Copy the live capture-engine registers into the shadow bank (``<``)."""
        self._transport.issue(b"<")

    def program_spock_registers(self) -> None:
        """Commit the shadow bank to the capture engine (``>``).

        Register stores stage values; this is what makes them take effect.
        """
        self._transport.issue(b">")

    def configure_device_hardware(self) -> None:
        """Apply hardware configuration such as comparator and AWG enables (``U``)."""
        self._transport.issue(b"U")

    def triggered_trace(self) -> None:
        """Arm a triggered capture (``D``).

        Replies follow asynchronously as the trace progresses; poll with
        :meth:`trace_status`.
        """
        self._transport.issue(b"D")

    def streaming_trace(self) -> None:
        """Begin a streaming capture (``T``)."""
        self._transport.issue(b"T")

    def cancel_trace(self) -> None:
        """Terminate an in-flight capture (``K``)."""
        self._transport.issue(b"K")

    def analog_dump_binary(self) -> None:
        """Begin a binary sample dump (``A``).

        The samples that follow are raw binary and are not reply-framed; read
        them with :meth:`bitscope.transport.Transport.read_bytes`.
        """
        self._transport.issue(b"A")

    def wavetable_write(self, data: bytes) -> None:
        """Write raw bytes into the generator wavetable (``W``).

        Each byte is pushed then stored with ``W``; a value equal to the
        previous one is left implicit, exactly as the register encoder omits an
        unchanged data register.

        Note that ``W`` is **uppercase** and unrelated to the lowercase ``w``
        EEPROM write opcode that :data:`bitscope.transport.DESTRUCTIVE_OPCODES`
        guards. Hex digits cannot contain a lowercase ``w``, so a wavetable
        write can never trip that guard.

        Parameters
        ----------
        data : bytes
            Sample values, one per wavetable entry.
        """
        parts: list[str] = []
        previous: int | None = None
        for byte in data:
            if byte != previous:
                parts.append(f"{byte:02x}")
                previous = byte
            parts.append("W")
        if parts:
            self._transport.issue("".join(parts).encode("ascii"))

    def synthesize_wavetable(self) -> None:
        """Generate a wavetable from the staged waveform parameters (``Y``)."""
        self._transport.issue(b"Y")

    def translate_wavetable(self) -> None:
        """Scale and offset the wavetable into the output buffer (``X``)."""
        self._transport.issue(b"X")

    def control_clock_generator(self) -> None:
        """Apply the staged clock-generator settings (``Z``)."""
        self._transport.issue(b"Z")

    def trace_status(self) -> tuple[int, int]:
        """Read one trace progress reply.

        Returns
        -------
        tuple
            ``(status_code, timestamp)`` --- the code is a
            :class:`~bitscope.capture.TraceStatus` value and the timestamp is in
            device clock ticks.
        """
        code, timestamp = self._transport.read_replies(2)
        return int(code, 16), int(timestamp, 16)

    def read_reply_int(self) -> int:
        """Read a single hexadecimal reply field as an integer."""
        return int(self._transport.read_replies(1)[0], 16)

    def read_bytes(self, count: int, timeout: float | None = None) -> bytes:
        """Read raw binary bytes, bypassing reply framing."""
        return self._transport.read_bytes(count, timeout)

    # -- registers ---------------------------------------------------------

    def get_register(self, name: str) -> float | int:
        """Read one register.

        Multi-byte registers are walked with ``np`` and reassembled
        little-endian.
        """
        reg = register(name)
        octets = bytearray()
        for command in encode_read(reg):
            self._transport.issue(command)
            octets.append(int(self._transport.read_payload(), 16))
        return reg.decode(bytes(octets))

    def set_registers(self, **values: float) -> bytes:
        """Write one or more registers.

        All writes are compiled into a single command, because each round trip
        costs a USB frame. Inside a :meth:`transaction` the *values* are staged
        and compiled together on exit, so the address pointer is seeded once for
        the whole batch rather than once per call.

        Returns
        -------
        bytes
            The command issued, or ``b""`` when staged inside a transaction --
            in that case the command does not exist yet.
        """
        if self._batch is not None:
            self._batch.update(values)
            return b""
        command = encode_writes(values)
        if command:
            self._transport.issue(command)
        return command

    @contextmanager
    def transaction(self, *, then: bytes = b"") -> Iterator[VirtualMachine]:
        """Batch register writes into one compiled command, issued on exit.

        Staged values are compiled together, so a batch spanning adjacent
        registers seeds the address pointer once. Writing the same register
        twice within a batch is last-write-wins.

        Write-only for the register part. Commands that produce replies must not
        be *staged*, because the reply count could not then be reconciled with
        the batch --- but see ``then``.

        Nothing is issued if the block raises.

        Parameters
        ----------
        then : bytes
            Opcodes appended to the compiled command and sent in the **same
            exchange**. Each exchange costs about 16 ms against the FTDI
            latency timer, so folding a trailing sequence in is worth roughly
            that much per opcode.

            Not every sequence tolerates this. Arming a trace as
            ``then=b">UD"`` returns data identical to issuing the three
            separately. Appending the dump start, ``then=b">A"``, silently
            returns **wrong samples** while still reporting success --- so
            verify any new batching against the unbatched path rather than
            assuming it is safe.
        """
        if self._batch is not None:
            raise RuntimeError("transactions do not nest")
        self._batch = {}
        try:
            yield self
        except BaseException:
            self._batch = None
            raise
        staged, self._batch = self._batch, None
        command = encode_writes(staged) + then
        if command:
            self._transport.issue(command)

    # -- introspection -----------------------------------------------------

    @staticmethod
    def register_names() -> list[str]:
        """Every register name known to the driver."""
        return sorted(REGISTERS)
