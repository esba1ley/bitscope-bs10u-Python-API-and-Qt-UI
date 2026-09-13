"""Hardware-in-the-loop tests. Requires a BS10U attached.

Run with ``pytest -m hardware``; the default suite deselects these. Override the
device node with ``--port``.

Everything here is confined to virtual-machine registers, which a reset clears.
Nothing is written to EEPROM.
"""

from __future__ import annotations

import re

import pytest

from bitscope.errors import EchoMismatchError

pytestmark = pytest.mark.hardware


def test_revision_has_the_expected_shape(device):
    """``BS`` + four-digit model + two-digit revision."""
    revision = device.revision()
    assert re.fullmatch(r"BS\d{6}", revision), revision


def test_this_unit_is_a_model_0010(device):
    revision = device.revision()
    assert revision.startswith("BS0010"), f"expected a BS10, got {revision}"


def test_post_reset_defaults_match_phase_0(device):
    """The idle state recorded during bench contact, re-read through the driver."""
    assert device.get_register("TraceMode") == 0
    assert device.get_register("BufferMode") == 0
    assert device.get_register("DumpMode") == 0
    assert device.get_register("ClockTicks") == 20
    assert device.get_register("ClockScale") == 1


def test_single_register_write_round_trip(device):
    """The write encoder is correct if the device reads back what we wrote."""
    device.set_registers(TraceMode=0x0E)
    assert device.get_register("TraceMode") == 0x0E
    device.set_registers(TraceMode=0)
    assert device.get_register("TraceMode") == 0


def test_multi_byte_write_round_trip(device):
    """Exercises the pointer walk and little-endian ordering on real silicon."""
    device.set_registers(ClockTicks=1000)
    assert device.get_register("ClockTicks") == 1000
    device.set_registers(ClockTicks=20)
    assert device.get_register("ClockTicks") == 20


def test_batched_write_round_trip(device):
    """A transaction spanning adjacent registers seeds the pointer once."""
    with device.transaction():
        device.set_registers(TraceOption=0x01)
        device.set_registers(TraceMode=0x0E)
    assert device.get_register("TraceOption") == 0x01
    assert device.get_register("TraceMode") == 0x0E


def test_reset_does_not_clear_the_register_file(device):
    """``!`` resynchronises the interpreter only -- registers survive it.

    This contradicts the obvious reading of "reset". Confirmed on hardware: the
    written value survives ``!``, a one-second settle, and a second ``!``. Code
    that wants a known device state must write it.
    """
    device.set_registers(ClockTicks=4321, TraceMode=0x0E)
    assert device.get_register("ClockTicks") == 4321

    device.reset()
    assert device.get_register("ClockTicks") == 4321
    assert device.get_register("TraceMode") == 0x0E

    device.reset()
    assert device.get_register("ClockTicks") == 4321


def test_echo_verification_actually_fires_on_a_bad_command(device):
    """A command the device cannot echo back must be caught, not ignored."""
    device.reset()
    with pytest.raises(EchoMismatchError):
        # 0x00 is not a valid opcode; the device will not echo it verbatim.
        device._transport.issue(b"\x00\x00\x00\x00")
    device.reset()


def test_the_attached_device_is_identified(device):
    """The model table resolves this unit rather than refusing it."""
    model = device.model()
    assert model.revision == "BS001003"
    assert "BS10U" in model.name


def test_measured_constants_still_match_the_hardware(device):
    """Guards against the model table drifting from the silicon it describes."""
    model = device.model()
    assert device.get_register("PrimaryClockN") == model["pll_prescale_n"]
    assert device.get_register("PrimaryClockM") == model["pll_multiplier_m"]


def test_allowlisted_registers_are_full_width_read_write(device):
    """Spot-check the writability survey through the public API."""
    for name, probe in (("ClockTicks", 0x55AA), ("TraceIntro", 0xAA55), ("DumpCount", 0x1234)):
        original = device.get_register(name)
        device.set_registers(**{name: probe})
        assert device.get_register(name) == probe, name
        device.set_registers(**{name: original})
