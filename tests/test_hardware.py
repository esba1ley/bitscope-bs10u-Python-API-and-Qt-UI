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


# -- Phase 3: triggered analog capture ------------------------------------
#
# These require the AWG output pin jumpered to CHA with grounds tied. Without
# the loopback the captures are flat and the signal tests fail; that is the
# intended signal, not a spurious pass.


@pytest.fixture
def loopback(device):
    """Run the generator at 1 kHz for the duration of a test."""
    from bitscope.generator import Waveform, start_waveform, stop_waveform

    plan = start_waveform(device, 1000.0, Waveform.SINE, low_v=0.0, high_v=3.3)
    try:
        yield plan
    finally:
        stop_waveform(device)


def _grab_set(device, **kwargs):
    """Capture and return the whole CaptureSet."""
    from bitscope.capture import capture

    params = {
        "period_s": 4e-3,
        "nsamples": 1000,
        "trigger_level": 0.5,
        "trigger_position": 0.25,
        "timeout_s": 0.1,
        "awg_running": True,
    }
    params.update(kwargs)
    return capture(device, **params)


def _grab(device, channel="A", **kwargs):
    """Capture and return one channel's trace."""
    kwargs.setdefault("channels", (channel,))
    return _grab_set(device, **kwargs)[channel]


def test_capture_returns_the_requested_sample_count(device, loopback, loopback_channel):
    result = _grab(device, loopback_channel)
    assert len(result) == result.plan.nsamples == 1000


def test_capture_triggers_rather_than_timing_out(device, loopback, loopback_channel):
    from bitscope.capture import TraceStatus

    result = _grab(device, loopback_channel)
    assert result.cause is TraceStatus.Done, "trace timed out; is the loopback wired?"
    assert result.trigger_index is not None


def test_the_trigger_lands_where_it_was_asked_to(device, loopback, loopback_channel):
    result = _grab(device, loopback_channel, trigger_position=0.25)
    assert result.trigger_index == pytest.approx(0.25 * len(result), abs=16)


def test_a_signal_is_actually_present(device, loopback, loopback_channel):
    result = _grab(device, loopback_channel)
    span = max(result.samples) - min(result.samples)
    assert span > result.full_scale * 0.05, "flat capture; is the AWG jumpered to CHA?"


def test_samples_are_within_the_representable_range(device, loopback, loopback_channel):
    result = _grab(device, loopback_channel)
    assert min(result.samples) >= 0
    assert max(result.samples) <= result.full_scale


def test_the_captured_frequency_matches_what_was_programmed(device, loopback, loopback_channel):
    """Self-consistency only: generator and sampler share the primary clock."""
    import numpy as np

    result = _grab(device, loopback_channel)
    samples = np.asarray(result.samples, dtype=float)
    centred = samples - samples.mean()
    spectrum = np.abs(np.fft.rfft(centred * np.hanning(len(centred))))
    peak = int(np.argmax(spectrum[1:]) + 1)
    measured = peak * result.sample_rate_sa_per_s / len(samples)
    assert measured == pytest.approx(loopback.actual_frequency_hz, rel=0.02)


def test_the_sample_rate_is_reported_as_unverified(device, loopback, loopback_channel):
    """It is derived from an inherited clock rate and must say so."""
    result = _grab(device, loopback_channel)
    assert result.sample_rate_is_verified is False
    assert any("inherited" in note for note in result.notes)


def test_repeat_captures_agree(device, loopback, loopback_channel):
    """The residual is dominated by deterministic distortion, not noise."""
    import numpy as np

    first = np.asarray(_grab(device, loopback_channel).samples, dtype=float)
    second = np.asarray(_grab(device, loopback_channel).samples, dtype=float)
    assert len(first) == len(second)
    correlation = np.corrcoef(first, second)[0, 1]
    assert correlation > 0.9


def test_capture_rejects_an_unknown_channel(device):
    from bitscope.capture import capture

    with pytest.raises(ValueError, match="channels must be from"):
        capture(device, channels=("C",))


def test_capture_rejects_a_trigger_on_an_uncaptured_channel(device):
    from bitscope.capture import capture

    with pytest.raises(ValueError, match="not among captured channels"):
        capture(device, channels=("A",), trigger="B")


def test_capture_rejects_duplicate_channels(device):
    from bitscope.capture import capture

    with pytest.raises(ValueError, match="duplicate channel"):
        capture(device, channels=("A", "A"))


def test_a_capture_set_reports_its_channels(device, loopback, loopback_channel):
    result = _grab_set(device, channels=(loopback_channel,))
    assert result.channels == [loopback_channel]
    assert len(result) == 1
    assert result[loopback_channel] is result[loopback_channel.lower()]
