"""Exceptions raised by the BitScope driver."""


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
