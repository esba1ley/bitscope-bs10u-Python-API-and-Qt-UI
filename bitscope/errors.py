"""Exceptions raised by the BitScope driver."""

from __future__ import annotations

import os


class BitScopeError(Exception):
    """Base class for every error raised by this package."""


class EchoMismatchError(BitScopeError):
    """The device did not echo back what was written.

    The link has lost framing. Recover with a virtual-machine reset; continuing
    to issue commands will produce increasingly confusing results.
    """

    def __init__(self, sent: bytes, received: bytes):
        self.sent = sent
        self.received = received
        super().__init__(f"echo mismatch: sent {sent!r}, received {received!r}")


class ReplyTimeoutError(BitScopeError):
    """The device did not produce an expected reply within the deadline."""


class ResetFailedError(BitScopeError):
    """The device did not acknowledge a virtual-machine reset."""


class UnknownRegisterError(BitScopeError, KeyError):
    """A register name is not present in the register map."""


class UnsafeCommandError(BitScopeError):
    """A command was refused because it can write non-volatile memory.

    The virtual machine's ``w`` opcode writes EEPROM at whatever address
    ``EepromAddress`` currently holds, with whatever ``EepromData`` holds. Both
    survive a reset, so a stray ``w`` writes stale data to a stale address --
    silently, and with no way back. Neither reference implementation of this
    protocol ever issues it and no specification for it survives, so the driver
    refuses it unless explicitly unlocked.
    """


class UnitsFileError(BitScopeError):
    """A per-unit constants file is missing, malformed or invalid.

    Raised rather than ignored: silently skipping a bad file is exactly how a
    calibrated unit ends up reporting itself uncalibrated with nobody noticing.
    The message names the file and, wherever they exist, the unit's serial, the
    offending key and (for YAML syntax errors) the line.

    Parameters
    ----------
    message : str
        What is wrong.
    path : str or os.PathLike, optional
        The units file.
    serial : str or None, optional
        The unit entry concerned.
    key : str or None, optional
        The key concerned: a constant name, a field, or ``schema``.
    line : int or None, optional
        The 1-based line, for YAML syntax errors.
    """

    def __init__(
        self,
        message: str,
        path: str | os.PathLike[str] | None = None,
        serial: str | None = None,
        key: str | None = None,
        line: int | None = None,
    ):
        self.path = path
        self.serial = serial
        self.key = key
        self.line = line
        where = []
        if path is not None:
            where.append(str(path))
        if line is not None:
            where.append(f"line {line}")
        if serial is not None:
            where.append(f"unit {serial!r}")
        if key is not None:
            where.append(f"key {key!r}")
        super().__init__(f"{', '.join(where)}: {message}" if where else message)
