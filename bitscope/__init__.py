"""A driver for the BitScope BS10U Pocket Analyzer.

Replaces the defunct vendor library (``bitlib`` / ``libBitLib``), which was
shipped only as 32-bit binaries and never built for arm64. This package talks to
the device's published ASCII virtual-machine protocol over a plain serial port.

See ``RESEARCH_RESULTS.md`` for why this approach, and ``.claude/ARCHITECTURE.md``
for the layering.
"""

from bitscope.errors import (
    BitScopeError,
    EchoMismatchError,
    ReplyTimeoutError,
    ResetFailedError,
    UnknownRegisterError,
    UnsafeCommandError,
)
from bitscope.models import MODELS, Constant, DeviceModel, Provenance, identify
from bitscope.registers import REGISTERS, Register, register
from bitscope.transport import FakeLink, Link, RecordingLink, SerialLink, Transport
from bitscope.vm import VirtualMachine, encode_read, encode_writes

__version__ = "0.1.0"

__all__ = [
    "MODELS",
    "REGISTERS",
    "BitScopeError",
    "Constant",
    "DeviceModel",
    "EchoMismatchError",
    "FakeLink",
    "Link",
    "Provenance",
    "RecordingLink",
    "Register",
    "ReplyTimeoutError",
    "ResetFailedError",
    "SerialLink",
    "Transport",
    "UnknownRegisterError",
    "UnsafeCommandError",
    "VirtualMachine",
    "encode_read",
    "encode_writes",
    "identify",
    "register",
]
