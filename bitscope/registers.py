"""The BitScope virtual-machine register map and its fixed-point codecs.

The register table below -- addresses, widths and fixed-point types -- is
**derived data**, inherited from ``jonathanhogg/scopething`` (Copyright (c) 2016,
Jonathan Hogg; BSD 2-Clause). See ``THIRD_PARTY_NOTICES.md`` for the verbatim
licence and D-0002 in ``.claude/decisions/`` for why this project derives rather
than reimplements it.

The rest of this package is MIT (D-0010). **This module is the exception**: the
derived table remains under BSD-2-Clause, so anyone vendoring this file alone
inherits that licence's notice requirement rather than MIT's.

Every semantic here was established against a BitScope BS05 and is **provisional
for the BS10U** until confirmed on the bench. Phase 0 confirmed the transport and
addressing layers match; it did not confirm that any individual register means
what the description says.

Fixed-point notation
--------------------
A dtype is a sign character followed by a width, optionally split by a point:

``U8``, ``U16``, ``U24``, ``U32``
    Unsigned integers of that many bits, little-endian.
``U0.16``
    Unsigned fraction. 16 bits total, scaled by 2**16, so the representable
    range is [0, 0.99998].
``S0.16``
    Signed fraction. 16 bits **total** -- not 16 fractional bits plus a sign --
    scaled by 2**16, giving [-0.5, 0.49998]. The name reads as though the range
    were [-1, 1); it is not. Inherited as-is and unverified against hardware.
``U16.16``
    Unsigned 16.16, 32 bits total, scaled by 2**16.
"""

from __future__ import annotations

import struct
from typing import NamedTuple

from bitscope.errors import UnknownRegisterError


class Register(NamedTuple):
    """One virtual-machine register.

    Attributes
    ----------
    base : int
        Address of the register's least-significant byte.
    dtype : str
        Fixed-point type string; see the module docstring.
    description : str
        Upstream's description, retained verbatim.
    """

    base: int
    dtype: str
    description: str

    @property
    def _sign(self) -> str:
        return self.dtype[0]

    @property
    def _bits(self) -> int:
        if "." in self.dtype:
            whole, fraction = (int(part) for part in self.dtype[1:].split(".", 1))
            return whole + fraction
        return int(self.dtype[1:])

    @property
    def _fraction_bits(self) -> int:
        if "." in self.dtype:
            return int(self.dtype.split(".", 1)[1])
        return 0

    @property
    def width(self) -> int:
        """Width in bytes."""
        return self._bits // 8

    @property
    def maximum_value(self) -> float | int:
        """Largest value this register can hold, in the register's own units."""
        bits = self._bits - (1 if self._sign == "S" else 0)
        raw_max = (1 << bits) - 1
        fraction = self._fraction_bits
        return raw_max / (1 << fraction) if fraction else raw_max

    @property
    def minimum_value(self) -> float | int:
        """Smallest value this register can hold, in the register's own units."""
        if self._sign == "U":
            return 0
        raw_min = -(1 << (self._bits - 1))
        fraction = self._fraction_bits
        return raw_min / (1 << fraction) if fraction else raw_min

    def encode(self, value: float) -> bytes:
        """Encode a value to its little-endian on-the-wire bytes.

        Out-of-range values are clamped rather than rejected, matching upstream
        behaviour.

        Parameters
        ----------
        value : float
            Value in the register's own units.

        Returns
        -------
        bytes
            Exactly ``self.width`` bytes, least-significant first.
        """
        fraction = self._fraction_bits
        raw = round(value * (1 << fraction)) if fraction else int(value)
        bits = self._bits
        if self._sign == "U":
            raw = min(max(0, raw), (1 << bits) - 1)
            packed = struct.pack("<I", raw)
        elif self._sign == "S":
            limit = 1 << (bits - 1)
            raw = min(max(-limit, raw), limit - 1)
            packed = struct.pack("<i", raw)
        else:
            raise TypeError(f"unrecognised dtype {self.dtype!r}")
        return packed[: self.width]

    def decode(self, data: bytes) -> float | int:
        """Decode little-endian on-the-wire bytes back to the register's units."""
        if len(data) != self.width:
            raise ValueError(
                f"{self.dtype} needs exactly {self.width} byte(s), got {len(data)}"
            )
        padded = bytes(data) + bytes(4 - len(data))
        if self._sign == "U":
            raw = struct.unpack("<I", padded)[0]
        elif self._sign == "S":
            # Sign-extend from the register's own width before unpacking.
            raw = struct.unpack("<I", padded)[0]
            if raw & (1 << (self._bits - 1)):
                raw -= 1 << self._bits
        else:
            raise TypeError(f"unrecognised dtype {self.dtype!r}")
        fraction = self._fraction_bits
        return raw / (1 << fraction) if fraction else raw


REGISTERS: dict[str, Register] = {
    "TriggerLogic": Register(
        0x05,
        "U8",
        "Trigger Logic, one bit per channel (0 => Low, 1 => High)",
    ),
    "TriggerMask": Register(
        0x06,
        "U8",
        "Trigger Mask, one bit per channel (0 => Don't Care, 1 => Active)",
    ),
    "SpockOption": Register(
        0x07,
        "U8",
        "Spock Option Register (see bit definition table for details)",
    ),
    "SampleAddress": Register(
        0x08,
        "U24",
        "Sample address (write) 24 bit",
    ),
    "SampleCounter": Register(
        0x0B,
        "U24",
        "Sample address (read) 24 bit",
    ),
    "TriggerIntro": Register(
        0x32,
        "U16",
        "Edge trigger intro filter counter (samples/2)",
    ),
    "TriggerOutro": Register(
        0x34,
        "U16",
        "Edge trigger outro filter counter (samples/2)",
    ),
    "TriggerValue": Register(
        0x44,
        "S0.16",
        "Digital (comparator) trigger (signed)",
    ),
    "TriggerTime": Register(
        0x40,
        "U32",
        "Stopwatch trigger time (ticks)",
    ),
    "ClockTicks": Register(
        0x2E,
        "U16",
        "Sample period (ticks)",
    ),
    "ClockScale": Register(
        0x14,
        "U16",
        "Sample clock divider",
    ),
    "TraceOption": Register(
        0x20,
        "U8",
        "Trace Mode Option bits",
    ),
    "TraceMode": Register(
        0x21,
        "U8",
        "Trace Mode (see Trace Mode Table)",
    ),
    "TraceIntro": Register(
        0x26,
        "U16",
        "Pre-trigger capture count (samples)",
    ),
    "TraceDelay": Register(
        0x22,
        "U32",
        "Delay period (uS)",
    ),
    "TraceOutro": Register(
        0x2A,
        "U16",
        "Post-trigger capture count (samples)",
    ),
    "Timeout": Register(
        0x2C,
        "U16",
        "Auto trace timeout (auto-ticks)",
    ),
    "Prelude": Register(
        0x3A,
        "U16",
        "Buffer prefill value",
    ),
    "BufferMode": Register(
        0x31,
        "U8",
        "Buffer mode",
    ),
    "DumpMode": Register(
        0x1E,
        "U8",
        "Dump mode",
    ),
    "DumpChan": Register(
        0x30,
        "U8",
        "Dump (buffer) Channel (0..127,128..254,255)",
    ),
    "DumpSend": Register(
        0x18,
        "U16",
        "Dump send (samples)",
    ),
    "DumpSkip": Register(
        0x1A,
        "U16",
        "Dump skip (samples)",
    ),
    "DumpCount": Register(
        0x1C,
        "U16",
        "Dump size (samples)",
    ),
    "DumpRepeat": Register(
        0x16,
        "U16",
        "Dump repeat (iterations)",
    ),
    "StreamIdent": Register(
        0x36,
        "U8",
        "Stream data token",
    ),
    "StampIdent": Register(
        0x3C,
        "U8",
        "Timestamp token",
    ),
    "AnalogEnable": Register(
        0x37,
        "U8",
        "Analog channel enable (bitmap)",
    ),
    "DigitalEnable": Register(
        0x38,
        "U8",
        "Digital channel enable (bitmap)",
    ),
    "SnoopEnable": Register(
        0x39,
        "U8",
        "Frequency (snoop) channel enable (bitmap)",
    ),
    "Cmd": Register(
        0x46,
        "U8",
        "Command Vector",
    ),
    "Mode": Register(
        0x47,
        "U8",
        "Operation Mode (per command)",
    ),
    "Option": Register(
        0x48,
        "U16",
        "Command Option (bits fields per command)",
    ),
    "Size": Register(
        0x4A,
        "U16",
        "Operation (unit/block) size",
    ),
    "Index": Register(
        0x4C,
        "U16",
        "Operation index (eg, P Memory Page)",
    ),
    "Address": Register(
        0x4E,
        "U16",
        "General purpose address",
    ),
    "Clock": Register(
        0x50,
        "U16",
        "Sample (clock) period (ticks)",
    ),
    "Modulo": Register(
        0x52,
        "U16",
        "Modulo Size (generic)",
    ),
    "Level": Register(
        0x54,
        "U0.16",
        "Output (analog) attenuation (unsigned)",
    ),
    "Offset": Register(
        0x56,
        "S0.16",
        "Output (analog) offset (signed)",
    ),
    "Mask": Register(
        0x58,
        "U16",
        "Translate source modulo mask",
    ),
    "Ratio": Register(
        0x5A,
        "U16.16",
        "Translate command ratio (phase step)",
    ),
    "Mark": Register(
        0x5E,
        "U16",
        "Mark count/phase (ticks/step)",
    ),
    "Space": Register(
        0x60,
        "U16",
        "Space count/phase (ticks/step)",
    ),
    "Rise": Register(
        0x82,
        "U16",
        "Rising edge clock (channel 1) phase (ticks)",
    ),
    "Fall": Register(
        0x84,
        "U16",
        "Falling edge clock (channel 1) phase (ticks)",
    ),
    "Control": Register(
        0x86,
        "U8",
        "Clock Control Register (channel 1)",
    ),
    "Rise2": Register(
        0x88,
        "U16",
        "Rising edge clock (channel 2) phase (ticks)",
    ),
    "Fall2": Register(
        0x8A,
        "U16",
        "Falling edge clock (channel 2) phase (ticks)",
    ),
    "Control2": Register(
        0x8C,
        "U8",
        "Clock Control Register (channel 2)",
    ),
    "Rise3": Register(
        0x8E,
        "U16",
        "Rising edge clock (channel 3) phase (ticks)",
    ),
    "Fall3": Register(
        0x90,
        "U16",
        "Falling edge clock (channel 3) phase (ticks)",
    ),
    "Control3": Register(
        0x92,
        "U8",
        "Clock Control Register (channel 3)",
    ),
    "EepromData": Register(
        0x10,
        "U8",
        "EE Data Register",
    ),
    "EepromAddress": Register(
        0x11,
        "U8",
        "EE Address Register",
    ),
    "ConverterLo": Register(
        0x64,
        "U0.16",
        "VRB ADC Range Bottom (D Trace Mode)",
    ),
    "ConverterHi": Register(
        0x66,
        "U0.16",
        "VRB ADC Range Top (D Trace Mode)",
    ),
    "TriggerLevel": Register(
        0x68,
        "U0.16",
        "Trigger Level (comparator, unsigned)",
    ),
    "LogicControl": Register(
        0x74,
        "U8",
        "Logic Control",
    ),
    "Rest": Register(
        0x78,
        "U16",
        "DAC (rest) level",
    ),
    "KitchenSinkA": Register(
        0x7B,
        "U8",
        "Kitchen Sink Register A",
    ),
    "KitchenSinkB": Register(
        0x7C,
        "U8",
        "Kitchen Sink Register B",
    ),
    "Map0": Register(
        0x94,
        "U8",
        "Peripheral Pin Select Channel 0",
    ),
    "Map1": Register(
        0x95,
        "U8",
        "Peripheral Pin Select Channel 1",
    ),
    "Map2": Register(
        0x96,
        "U8",
        "Peripheral Pin Select Channel 2",
    ),
    "Map3": Register(
        0x97,
        "U8",
        "Peripheral Pin Select Channel 3",
    ),
    "Map4": Register(
        0x98,
        "U8",
        "Peripheral Pin Select Channel 4",
    ),
    "Map5": Register(
        0x99,
        "U8",
        "Peripheral Pin Select Channel 5",
    ),
    "Map6": Register(
        0x9A,
        "U8",
        "Peripheral Pin Select Channel 6",
    ),
    "Map7": Register(
        0x9B,
        "U8",
        "Peripheral Pin Select Channel 7",
    ),
    "PrimaryClockN": Register(
        0xF7,
        "U8",
        "PLL prescale (DIV N)",
    ),
    "PrimaryClockM": Register(
        0xF8,
        "U16",
        "PLL multiplier (MUL M)",
    ),
}
"""The register map, keyed by upstream's register names."""


def register(name: str) -> Register:
    """Look up a register by name.

    Raises
    ------
    UnknownRegisterError
        If no register of that name exists.
    """
    try:
        return REGISTERS[name]
    except KeyError:
        raise UnknownRegisterError(name) from None
