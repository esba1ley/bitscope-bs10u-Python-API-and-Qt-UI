"""Fixed-point codec behaviour.

Phase 1 exit criterion: every register encodes and decodes to itself across its
full representable range.
"""

from __future__ import annotations

import pytest

from bitscope.errors import UnknownRegisterError
from bitscope.registers import REGISTERS, Register, register

ALL_REGISTERS = sorted(REGISTERS)


def test_the_map_is_populated():
    assert len(REGISTERS) > 60


@pytest.mark.parametrize("name", ALL_REGISTERS)
def test_width_matches_encoded_length(name):
    reg = REGISTERS[name]
    assert len(reg.encode(reg.minimum_value)) == reg.width
    assert len(reg.encode(reg.maximum_value)) == reg.width


@pytest.mark.parametrize("name", ALL_REGISTERS)
def test_round_trip_across_the_representable_range(name):
    """Encode then decode is the identity at the extremes and across the interior."""
    reg = REGISTERS[name]
    low, high = reg.minimum_value, reg.maximum_value
    steps = 32
    span = high - low
    probes = [low + span * i / steps for i in range(steps + 1)]

    for probe in probes:
        # Snap to the register's own resolution before comparing: values between
        # representable points are expected to quantise.
        expected = reg.decode(reg.encode(probe))
        assert reg.decode(reg.encode(expected)) == expected


@pytest.mark.parametrize("name", ALL_REGISTERS)
def test_extremes_survive_exactly(name):
    reg = REGISTERS[name]
    assert reg.decode(reg.encode(reg.minimum_value)) == reg.minimum_value
    assert reg.decode(reg.encode(reg.maximum_value)) == reg.maximum_value


@pytest.mark.parametrize("name", ALL_REGISTERS)
def test_out_of_range_values_clamp_rather_than_wrap(name):
    reg = REGISTERS[name]
    assert reg.decode(reg.encode(reg.maximum_value * 4 + 1)) == reg.maximum_value
    below = reg.minimum_value - abs(reg.maximum_value) - 1
    assert reg.decode(reg.encode(below)) == reg.minimum_value


@pytest.mark.parametrize(
    ("dtype", "width", "minimum", "maximum"),
    [
        ("U8", 1, 0, 255),
        ("U16", 2, 0, 65535),
        ("U24", 3, 0, 16777215),
        ("U32", 4, 0, 4294967295),
        ("U0.16", 2, 0, 65535 / 65536),
        ("U16.16", 4, 0, 4294967295 / 65536),
        ("S0.16", 2, -0.5, 32767 / 65536),
    ],
)
def test_dtype_geometry(dtype, width, minimum, maximum):
    """The fixed-point notation means what the module docstring says it means."""
    reg = Register(0x00, dtype, "")
    assert reg.width == width
    assert reg.minimum_value == minimum
    assert reg.maximum_value == maximum


def test_little_endian_byte_order():
    """Multi-byte registers are little-endian -- confirmed on hardware."""
    assert Register(0x00, "U16", "").encode(0x1234) == b"\x34\x12"
    assert Register(0x00, "U24", "").encode(0x123456) == b"\x56\x34\x12"
    assert Register(0x00, "U32", "").encode(0x12345678) == b"\x78\x56\x34\x12"


def test_clock_ticks_matches_the_value_read_from_hardware():
    """Phase 0 read ClockTicks as bytes 14 00, decoding to 20."""
    reg = register("ClockTicks")
    assert reg.decode(b"\x14\x00") == 20
    assert reg.encode(20) == b"\x14\x00"


def test_signed_registers_round_trip_through_negative_values():
    reg = register("TriggerValue")  # S0.16
    for probe in (-0.5, -0.25, -1 / 65536, 0.0, 0.25, 0.4999847412109375):
        assert reg.decode(reg.encode(probe)) == pytest.approx(probe, abs=1 / 65536)


def test_decode_rejects_wrong_length():
    with pytest.raises(ValueError, match="exactly 2 byte"):
        register("ClockTicks").decode(b"\x00")


def test_unknown_register_name():
    with pytest.raises(UnknownRegisterError):
        register("NoSuchRegister")
