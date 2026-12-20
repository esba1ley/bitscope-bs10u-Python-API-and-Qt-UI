"""Hardware-in-the-loop tests. Requires a BS10U attached.

Run with ``pytest -m hardware``; the default suite deselects these. Choose the
unit with ``--port`` or ``--serial``; with two attached, one is required.

Everything here is confined to virtual-machine registers, which a reset clears.
Nothing is written to EEPROM.
"""

from __future__ import annotations

import math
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
    """The reported index must match the requested position to within a sample.

    The tolerance used to be sixteen samples, which hid an eight-sample error
    in the reported index --- see JOURNAL C-24.
    """
    result = _grab(device, loopback_channel, trigger_position=0.25)
    assert result.trigger_index == pytest.approx(0.25 * len(result), abs=1)


def test_a_signal_is_actually_present(device, loopback, loopback_channel):
    result = _grab(device, loopback_channel)
    span = max(result.samples) - min(result.samples)
    assert span > result.full_scale * 0.05, "flat capture; is the AWG jumpered to CHA?"


def test_dual_channel_capture_keeps_its_channels_straight(device, loopback, loopback_channel):
    """The jumpered channel must carry the signal every time, not most of the time.

    Repeated because the fault is intermittent: a single capture passes about
    three times in four, which is exactly how it went unnoticed.
    """
    other = "B" if loopback_channel == "A" else "A"
    wrong = 0
    for index in range(30):
        # A single-channel capture first is what provokes the fault this guards
        # against (JOURNAL C-13). Without one, 30 dual captures in a row come
        # back correct and a regression would stay hidden.
        _grab_set(device, channels=(("A", "B")[index % 2],))
        both = _grab_set(device, channels=("A", "B"))
        quiet = max(both[other].samples) - min(both[other].samples)
        live = max(both[loopback_channel].samples) - min(both[loopback_channel].samples)
        if quiet > live:
            wrong += 1
    assert wrong == 0, (
        f"{wrong} of 30 dual-channel captures put the signal on {other} when the "
        f"generator is jumpered to {loopback_channel}"
    )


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


def test_the_sample_rate_is_verified_only_for_a_trusted_unit_clock(
    device, loopback, loopback_channel, port, request
):
    """A capture's rate is verified exactly when the unit's own clock is trusted.

    Unit 1's clock was measured against an external reference on 2026-09-20,
    but that holds only with its units-file entry selected; without it the
    clock is the vendor nominal and the capture must say so in a note.
    """
    _, trusted = _units_file_trust(port)
    expected = trusted("primary_clock_rate_hz")
    result = _grab(device, loopback_channel)
    assert result.sample_rate_is_verified is expected
    assert any("not established on this unit" in note for note in result.notes) is not expected
    wanted = request.config.getoption("--expect-absolute")
    if wanted is not None:
        assert result.sample_rate_is_verified is (wanted == "yes")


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


# -- waveform shapes, by harmonic signature -------------------------------
#
# Shape is checked spectrally rather than by comparing samples, because a
# harmonic signature is invariant to phase, trigger position, gain and offset --
# none of which this test should care about. The expected levels come from
# Fourier series, and measured values agree with them to about 0.1 dB:
#
#   sawtooth   all harmonics, amplitude 1/n   -> h2 -6.0, h3 -9.5, h5 -14.0
#   square     odd harmonics, amplitude 1/n   -> h3 -9.5, h5 -14.0, evens absent
#   triangle   odd harmonics, amplitude 1/n^2 -> h3 -19.1, h5 -28.0, evens absent

SHAPE_F0 = 1000.0
HARMONIC_TOL_DB = 2.0


def _harmonic_levels(samples, rate, fundamental, count=7):
    """Harmonic levels relative to the fundamental, in dB."""
    import numpy as np

    y = np.asarray(samples, dtype=float)
    y = y - y.mean()
    window = np.hanning(len(y))
    magnitude = np.abs(np.fft.rfft(y * window)) / (window.sum() / 2)
    freq = np.fft.rfftfreq(len(y), 1 / rate)

    def level(target):
        band = np.abs(freq - target) < 30
        return magnitude[band].max() if band.any() else 1e-12

    base = level(fundamental)
    return {
        k: 20 * np.log10(max(level(k * fundamental), 1e-12) / base) for k in range(2, count + 1)
    }


def _shape_harmonics(device, shape, channel):
    """Drive a shape and return its harmonic levels."""
    from bitscope.capture import ConfigurationError, capture
    from bitscope.generator import start_waveform, stop_waveform

    start_waveform(device, SHAPE_F0, shape, low_v=0.0, high_v=3.3, min_samples=10)
    try:
        params = {
            "channels": (channel,),
            "period_s": 40e-3,
            "nsamples": 6000,
            "trigger_level": 0.5,
            "awg_running": True,
        }
        try:
            result = capture(device, timeout_s=0.05, **params)[channel]
        except ConfigurationError:
            result = capture(device, timeout_s=None, **params)[channel]
    finally:
        stop_waveform(device)
    return _harmonic_levels(result.samples, result.sample_rate_sa_per_s, SHAPE_F0)


def test_a_sine_has_no_significant_harmonics(device, loopback_channel):
    from bitscope.generator import Waveform

    levels = _shape_harmonics(device, Waveform.SINE, loopback_channel)
    assert max(levels.values()) < -30, levels


def test_a_builtin_square_has_odd_harmonics_falling_as_one_over_n(device, loopback_channel):
    from bitscope.generator import Waveform

    levels = _shape_harmonics(device, Waveform.SQUARE, loopback_channel)
    for order, expected in ((3, -9.54), (5, -13.98), (7, -16.90)):
        assert levels[order] == pytest.approx(expected, abs=HARMONIC_TOL_DB), levels
    for order in (2, 4, 6):
        assert levels[order] < -30, levels


def test_a_builtin_triangle_has_odd_harmonics_falling_as_one_over_n_squared(
    device, loopback_channel
):
    from bitscope.generator import Waveform

    levels = _shape_harmonics(device, Waveform.TRIANGLE, loopback_channel)
    for order, expected in ((3, -19.08), (5, -27.96), (7, -33.80)):
        assert levels[order] == pytest.approx(expected, abs=HARMONIC_TOL_DB), levels
    for order in (2, 4, 6):
        assert levels[order] < -50, levels


def test_a_custom_sawtooth_has_every_harmonic_falling_as_one_over_n(device, loopback_channel):
    """The device has no built-in sawtooth; this exercises the wavetable path.

    A sawtooth is the shape that distinguishes the custom path best: unlike
    triangle and square it contains even harmonics too.
    """
    from bitscope.generator import sawtooth_table

    levels = _shape_harmonics(device, sawtooth_table(), loopback_channel)
    for order in range(2, 8):
        expected = 20 * math.log10(1 / order)
        assert levels[order] == pytest.approx(expected, abs=HARMONIC_TOL_DB), levels


def test_a_custom_table_reproduces_the_builtin_it_imitates(device, loopback_channel):
    """A written triangle must match the device's own synthesised triangle."""
    from bitscope.generator import Waveform, triangle_table

    builtin = _shape_harmonics(device, Waveform.TRIANGLE, loopback_channel)
    custom = _shape_harmonics(device, triangle_table(), loopback_channel)
    for order in (3, 5, 7):
        assert custom[order] == pytest.approx(builtin[order], abs=HARMONIC_TOL_DB), (
            builtin,
            custom,
        )


def test_a_custom_square_matches_the_builtin_square(device, loopback_channel):
    from bitscope.generator import Waveform, square_table

    builtin = _shape_harmonics(device, Waveform.SQUARE, loopback_channel)
    custom = _shape_harmonics(device, square_table(), loopback_channel)
    for order in (3, 5, 7):
        assert custom[order] == pytest.approx(builtin[order], abs=HARMONIC_TOL_DB), (
            builtin,
            custom,
        )


def test_superimposed_tones_appear_at_their_own_frequencies(device, loopback_channel):
    """The whole point of the custom wavetable path."""
    import numpy as np

    from bitscope.capture import ConfigurationError, capture
    from bitscope.generator import start_waveform, stop_waveform, tone_sum_table

    tones = [1000.0, 1500.0, 225.0]
    fundamental, table = tone_sum_table(tones)
    assert fundamental == 25

    start_waveform(device, fundamental, table, low_v=0.0, high_v=3.3, min_samples=10)
    try:
        params = {
            "channels": (loopback_channel,),
            "period_s": 80e-3,
            "nsamples": 6000,
            "trigger_level": 0.5,
            "awg_running": True,
        }
        try:
            result = capture(device, timeout_s=0.05, **params)[loopback_channel]
        except ConfigurationError:
            result = capture(device, timeout_s=None, **params)[loopback_channel]
    finally:
        stop_waveform(device)

    y = np.asarray(result.samples, dtype=float)
    y -= y.mean()
    window = np.hanning(len(y))
    magnitude = np.abs(np.fft.rfft(y * window))
    freq = np.fft.rfftfreq(len(y), 1 / result.sample_rate_sa_per_s)
    peak = magnitude.max()
    for tone in tones:
        band = np.abs(freq - tone) < 30
        assert magnitude[band].max() > peak * 0.1, f"{tone} Hz missing"


def test_a_wavetable_of_the_wrong_length_is_refused(device):
    from bitscope.generator import start_waveform

    with pytest.raises(ValueError, match="exactly 1024 values"):
        start_waveform(device, 1000.0, [0.5] * 100)


# -- Phase 4: counts to volts ---------------------------------------------
#
# These are partly self-referential: the calibration was fitted against the same
# generator these tests use as a source. What they establish is that the *model*
# predicts behaviour at settings it was not fitted at, and that the whole path
# from converter registers through capture to volts is wired up consistently.
# They cannot establish absolute accuracy; that needs a known DC source.


def _volts(device, low_v, high_v, channel):
    """Capture the generator through a requested window and convert to volts."""
    from bitscope.calibrate import calibration_for
    from bitscope.capture import ConfigurationError, capture

    cal = calibration_for(device.model())
    lo, hi = cal.settings_for(low_v, high_v)
    params = {
        "channels": (channel,),
        "period_s": 4e-3,
        "nsamples": 1000,
        "trigger_level": 0.5,
        "awg_running": True,
        "converter_lo": lo,
        "converter_hi": hi,
    }
    try:
        result = capture(device, timeout_s=0.05, **params)[channel]
    except ConfigurationError:
        result = capture(device, timeout_s=None, **params)[channel]
    return cal.counts_to_volts(result.samples, lo, hi)


@pytest.mark.parametrize(("low_v", "high_v"), [(-1.0, 4.5), (-2.0, 5.0), (-0.5, 4.0)])
def test_the_generator_rails_land_where_the_model_says(
    device, loopback, loopback_channel, low_v, high_v
):
    """At windows the calibration was not fitted at, 0 V and 3.3 V still land right."""
    volts = _volts(device, low_v, high_v, loopback_channel)
    assert min(volts) == pytest.approx(0.0, abs=0.15)
    assert max(volts) == pytest.approx(3.3, abs=0.15)


def test_a_narrower_window_resolves_more_finely(device, loopback, loopback_channel):
    """Narrowing the window must not change the volts, only the resolution."""
    wide = _volts(device, -4.0, 8.0, loopback_channel)
    narrow = _volts(device, -0.5, 4.0, loopback_channel)
    for measured in (wide, narrow):
        assert min(measured) == pytest.approx(0.0, abs=0.2)
        assert max(measured) == pytest.approx(3.3, abs=0.2)


def test_the_converter_clamp_is_where_it_was_measured(device, loopback, loopback_channel):
    """Below the clamp, ConverterLo stops moving the window bottom.

    Takes the ``loopback`` fixture so it has a signal of its own. It used to
    pass ``awg_running=True`` without starting anything, and worked only
    because ``stop_waveform`` did not stop the generator (C-17): whichever test
    ran last had left one running. With that fixed, this measured noise --- 16
    and 32 counts --- and a 2 % tolerance on noise fails.
    """
    from bitscope.capture import ConfigurationError, capture

    spans = []
    # All three are inside the fully-pinned region, so the window -- and
    # therefore the span for a fixed input -- must be identical.
    for lo in (0.02, 0.05, 0.075):
        params = {
            "channels": (loopback_channel,),
            "period_s": 4e-3,
            "nsamples": 1000,
            "trigger_level": 0.5,
            "awg_running": True,
            "converter_lo": lo,
            "converter_hi": 0.9,
        }
        try:
            result = capture(device, timeout_s=0.05, **params)[loopback_channel]
        except ConfigurationError:
            result = capture(device, timeout_s=None, **params)[loopback_channel]
        spans.append(max(result.samples) - min(result.samples))
    # Identical windows give identical spans for the same input.
    assert max(spans) - min(spans) < 0.02 * max(spans), spans


def _units_file_trust(port):
    """Return the port's FTDI serial and a predicate over its units-file entry.

    The serial comes from port enumeration, not from the model under test, so
    an expectation built from it is independent of the lookup it checks.
    """
    from bitscope.transport import SerialLink
    from bitscope.units import load_units

    serial = next((i.serial_number for i in SerialLink.ports() if i.device == port), None)
    if serial is None:
        pytest.fail(
            f"{port} is not among the enumerated BitScope ports; cannot key the units file"
        )
    entry = load_units().units.get(serial)
    constants = {} if entry is None else entry.constants

    def trusted(name):
        return name in constants and constants[name].trusted

    return serial, trusted


def test_the_calibration_reports_itself_as_absolute(device, port, request):
    """Every absolute flag follows the attached unit's own entry in the units file.

    Unit 1's scale was referred to an external 3.3 V rail on 2026-09-20. The
    expectations are computed from the units file by the unit's FTDI serial,
    taken from the port enumeration rather than from the model under test, and
    by the rules restated here rather than imported: the clock alone decides the
    seconds flag; the converter needs its scale, offset and bottom limit trusted;
    a channel's volts need the converter and that channel's gain and offset all
    trusted (D-0032). A miswired file or lookup therefore
    fails here instead of agreeing with itself. With ``--expect-absolute``,
    every flag must also equal the stated answer. A flag says the axis is
    anchored outside the instrument, not that it is accurate.
    """
    from bitscope.calibrate import calibration_for
    from bitscope.scope import Scope
    from bitscope.units import load_units

    serial, trusted = _units_file_trust(port)

    # Every converter constant that carries volts must be trusted, not the
    # scale alone (D-0032); lo_min and hi_max are register codes.
    scale = all(
        trusted(name)
        for name in ("converter_scale_v", "converter_offset_v", "converter_bottom_limit_v")
    )
    expected = {
        "converter": scale,
        "seconds": trusted("primary_clock_rate_hz"),
        **{
            f"volts {ch}": scale
            and trusted(f"channel_{ch.lower()}_gain")
            and trusted(f"channel_{ch.lower()}_offset_v")
            for ch in ("A", "B")
        },
    }

    model = device.model()
    assert model.serial == serial
    # Built over the open machine, not a second port: never close it here.
    scope = Scope(vm=device)
    actual = {
        "converter": calibration_for(model).is_absolute,
        "seconds": scope.seconds_are_absolute,
        **{
            f"volts {ch}": scope.calibration.is_absolute and scope.correction(ch).is_absolute
            for ch in ("A", "B")
        },
    }
    assert actual == expected, f"units file {load_units().path} entry {serial}"
    assert scope.volts_are_absolute == (expected["volts A"] and expected["volts B"])
    wanted = request.config.getoption("--expect-absolute")
    if wanted is not None:
        assert actual == dict.fromkeys(expected, wanted == "yes")


# -- Phase 5: the instrument API ------------------------------------------


@pytest.fixture
def scope(port):
    """Yield a Scope over the real instrument."""
    from bitscope.scope import Scope

    instrument = Scope(port)
    try:
        yield instrument
    finally:
        instrument.close()


def test_a_scope_identifies_itself(scope):
    assert scope.revision == "BS001003"
    assert "BS001003" in repr(scope)


def test_the_widest_window_spans_the_converter_range(scope):
    bottom, top = scope.widest_window_v
    assert bottom < 0 < top
    assert top - bottom > 10.0


def test_a_trace_comes_back_in_volts_and_seconds(scope, loopback_channel):
    scope.generate(1000.0)
    try:
        trace = scope.capture(channels=(loopback_channel,), duration_s=4e-3, volts=(-1.0, 4.5))[
            loopback_channel
        ]
    finally:
        scope.stop_generator()

    assert len(trace) == 1000
    assert trace.triggered
    assert not trace.clipped()
    # A 0-3.3 V generator output, measured through the calibration.
    assert trace.peak_to_peak_v == pytest.approx(3.3, abs=0.2)
    assert trace.mean_v == pytest.approx(1.65, abs=0.2)


def test_the_time_axis_is_zeroed_at_the_trigger(scope, loopback_channel):
    scope.generate(1000.0)
    try:
        trace = scope.capture(channels=(loopback_channel,), duration_s=4e-3)[loopback_channel]
    finally:
        scope.stop_generator()
    assert trace.seconds[trace.trigger_index] == pytest.approx(0.0, abs=1e-9)
    assert trace.seconds[0] < 0 < trace.seconds[-1]
    assert trace.duration_s == pytest.approx(4e-3, rel=0.05)


def test_a_narrower_window_gives_the_same_volts(scope, loopback_channel):
    """Changing resolution must not change the measurement."""
    scope.generate(1000.0)
    try:
        wide = scope.capture(channels=(loopback_channel,), duration_s=4e-3, volts=(-4.0, 8.0))[
            loopback_channel
        ]
        narrow = scope.capture(
            channels=(loopback_channel,), duration_s=4e-3, volts=(-0.5, 4.0)
        )[loopback_channel]
    finally:
        scope.stop_generator()
    assert narrow.peak_to_peak_v == pytest.approx(wide.peak_to_peak_v, abs=0.2)
    assert narrow.mean_v == pytest.approx(wide.mean_v, abs=0.2)


def test_a_trace_carries_its_scopes_absolute_flags(scope, loopback_channel, request):
    """A trace reports the axes its own unit has anchored, and no others.

    Unit 1's calibrations were closed on 2026-09-20 against separate
    references, so the two flags are independent: either may hold without the
    other. Which of them hold for the attached unit is pinned to its units-file
    entry by :func:`test_the_calibration_reports_itself_as_absolute`; this test
    checks a capture passes them through. Neither flag claims accuracy.
    """
    scope.generate(1000.0)
    try:
        trace = scope.capture(channels=(loopback_channel,), duration_s=4e-3)[loopback_channel]
    finally:
        scope.stop_generator()
    volts = scope.calibration.is_absolute and scope.correction(loopback_channel).is_absolute
    assert trace.seconds_are_absolute is scope.seconds_are_absolute
    assert trace.volts_are_absolute is volts
    wanted = request.config.getoption("--expect-absolute")
    if wanted is not None:
        assert (trace.seconds_are_absolute, trace.volts_are_absolute) == (wanted == "yes",) * 2


def test_the_time_axis_zero_lands_on_the_triggering_edge(scope, loopback_channel):
    """t=0 must be where the signal actually crosses the trigger level.

    It was eight samples early, because the reported trigger index was
    ``trace_intro`` and excluded the edge filter the device counts before
    declaring a trigger. Nothing caught it: the tests compared the *reported*
    index against the *requested* position with a tolerance wider than the
    error, and never once looked at the waveform. JOURNAL C-24.

    **A square wave is essential here, not incidental.** The first version of
    this test used a sine and failed at +18.7 samples with the fix in place. A
    slow sine crosses the trigger level at only about 0.02 V per sample, so any
    disagreement between the comparator threshold and the ADC's reading of the
    same voltage becomes tens of samples of apparent *timing* error --- it was
    0.36 V at the time, which is what C-26 later turned out to be. C-26 is
    fixed and the disagreement is now under 25 mV, so a sine would pass today;
    the square stays because the test should not depend on that staying true.
    JOURNAL C-25.
    """
    import numpy as np

    from bitscope.capture import TraceStatus
    from bitscope.generator import Waveform

    level = 1.65
    scope.generate(1000.0, waveform=Waveform.SQUARE)
    try:
        trace = scope.capture(
            channels=(loopback_channel,),
            duration_s=4e-3,
            samples=2000,
            volts=(-1.0, 4.5),
            trigger_level_v=level,
            trigger_position=0.25,
            timeout_s=0.3,
        )[loopback_channel]
    finally:
        scope.stop_generator()

    assert trace.cause is TraceStatus.Done, "no trigger; is the AWG jumpered?"
    y, t = trace.volts, trace.seconds
    side = np.sign(y - level)
    rising = np.where((side[:-1] < 0) & (side[1:] >= 0))[0]
    assert len(rising), "no rising crossing of the trigger level in the record"
    frac = (level - y[rising]) / (y[rising + 1] - y[rising])
    times = t[rising] + frac * (t[rising + 1] - t[rising])
    nearest = times[np.argmin(np.abs(times))] * trace.sample_rate_hz
    assert abs(nearest) < 3.0, (
        f"the triggering edge sits {nearest:+.1f} samples from t=0; only the "
        "analog trigger delay of a sample or two should separate them"
    )


@pytest.mark.parametrize("level", [0.5, 1.2, 2.0, 2.8])
def test_the_trigger_fires_at_the_voltage_it_was_asked_for(scope, loopback_channel, level):
    """A linear ramp makes the threshold directly readable at ``t = 0``.

    The level used to be normalised against the requested capture window rather
    than the converter's full range. Inside a (-1, 4.5) window that made asking
    for 1.60 V fire at 1.13 V and asking for 2.20 V fire at 3.13 V, while any
    level outside roughly 1.27--2.25 V never fired at all --- the capture fell
    back to its timeout with nothing to say about it. JOURNAL C-26.
    """
    from bitscope.capture import TraceStatus
    from bitscope.generator import Waveform

    scope.generate(500.0, waveform=Waveform.TRIANGLE)
    try:
        trace = scope.capture(
            channels=(loopback_channel,),
            duration_s=4e-3,
            samples=2000,
            volts=(-1.0, 4.5),
            trigger_level_v=level,
            trigger_position=0.25,
            timeout_s=0.3,
        )[loopback_channel]
    finally:
        scope.stop_generator()

    assert trace.cause is TraceStatus.Done, (
        f"no trigger at {level} V on a 0-3.3 V ramp: the threshold is landing "
        "outside the signal entirely"
    )
    assert trace.volts[trace.trigger_index] == pytest.approx(level, abs=0.15)


@pytest.mark.parametrize("duration_s,samples", [(2e-3, 4000), (1e-3, 4000), (5e-4, 4000)])
def test_fast_capture_modes_report_the_same_amplitude_as_slow_ones(
    scope, loopback_channel, duration_s, samples
):
    """A 1-byte capture mode must not come back 256x too small.

    At 2 MSa/s and above the planner switches to a 1-byte mode, and
    ``counts_to_volts`` was dividing by a 16-bit full scale regardless. The
    counts were always correct; only the conversion was wrong, which is why
    this is checked in volts against a 2-byte capture of the same signal.
    JOURNAL C-27.
    """
    from bitscope.generator import Waveform

    scope.generate(2000.0, waveform=Waveform.SQUARE)
    try:
        slow = scope.capture(
            channels=(loopback_channel,),
            duration_s=4e-3,
            samples=2000,
            volts=(-1.0, 4.5),
            timeout_s=0.3,
        )[loopback_channel]
        fast = scope.capture(
            channels=(loopback_channel,),
            duration_s=duration_s,
            samples=samples,
            volts=(-1.0, 4.5),
            timeout_s=0.3,
        )[loopback_channel]
    finally:
        scope.stop_generator()

    assert slow.peak_to_peak_v > 1.0, "no signal on the slow capture; is the AWG jumpered?"
    assert fast.peak_to_peak_v == pytest.approx(slow.peak_to_peak_v, rel=0.25), (
        f"fast mode reports {fast.peak_to_peak_v:.3f} V p-p against "
        f"{slow.peak_to_peak_v:.3f} V for the same signal"
    )


def test_a_shot_mode_capture_reports_its_two_sample_rates(scope, loopback_channel):
    """Shot modes fill the pre-trigger buffer at a fixed rate, not the asked one.

    Measured 2026-09-21 by peak spacing either side of the trigger: the
    pre-trigger rate is primary_clock / 8 for every AnalogShot tick value from
    2 to 5, while the post-trigger rate is the one requested. A uniform time
    axis put every pre-trigger sample at the wrong time. JOURNAL C-30.
    """
    import numpy as np

    from bitscope.capture import TraceStatus
    from bitscope.generator import Waveform

    scope.generate(50000.0, waveform=Waveform.SINE, min_samples=20)
    try:
        # 4000 samples over 0.5 ms selects AnalogShot at ticks 5.
        trace = scope.capture(
            channels=(loopback_channel,),
            duration_s=0.5e-3,
            samples=4000,
            volts=(-1.0, 4.5),
            trigger_level_v=1.65,
            trigger_position=0.25,
            timeout_s=0.3,
        )[loopback_channel]
    finally:
        scope.stop_generator()

    assert trace.cause is TraceStatus.Done
    assert not trace.uniformly_sampled, "AnalogShot should report two rates"
    clock = scope.model["primary_clock_rate_hz"]
    assert trace.pre_trigger_sample_rate_hz == pytest.approx(clock / 8, rel=1e-6)
    assert trace.sample_rate_hz == pytest.approx(clock / 5, rel=1e-6)

    # The time axis must change spacing at the trigger, not run uniformly.
    steps = np.diff(trace.seconds)
    assert steps[0] == pytest.approx(8 / clock, rel=1e-6)
    assert steps[-1] == pytest.approx(5 / clock, rel=1e-6)


def test_a_shot_mode_post_trigger_span_measures_the_right_frequency(scope, loopback_channel):
    """The uniform span is what analysis must use, and it gives the right answer.

    Estimating across the whole record reported 56.4 kHz for a 50.0 kHz tone;
    the post-trigger span alone gets it right. JOURNAL C-30.
    """
    from bitscope.analysis import estimate_frequency_crossings
    from bitscope.capture import TraceStatus
    from bitscope.generator import Waveform

    plan = scope.generate(50000.0, waveform=Waveform.SINE, min_samples=20)
    try:
        trace = scope.capture(
            channels=(loopback_channel,),
            duration_s=0.5e-3,
            samples=4000,
            volts=(-1.0, 4.5),
            trigger_level_v=1.65,
            trigger_position=0.25,
            timeout_s=0.3,
        )[loopback_channel]
    finally:
        scope.stop_generator()

    assert trace.cause is TraceStatus.Done
    volts, rate = trace.uniform_span()
    assert len(volts) < len(trace.volts), "the span should drop the pre-trigger part"
    measured = estimate_frequency_crossings(volts, rate)
    assert measured == pytest.approx(plan.actual_frequency_hz, rel=0.02)


def test_an_untriggered_shot_mode_capture_measures_the_right_frequency(scope, loopback_channel):
    """A timed-out shot capture is uniform at the pre-trigger rate, and says so.

    Measured 2026-12-18 at 8, 10 and 20 MSa/s: an AnalogShot capture that
    never triggers stays at primary_clock / 8 throughout. Reported at the
    requested rate, a 50 kHz tone read 100 kHz at 10 MSa/s. JOURNAL C-46.
    """
    from bitscope.analysis import estimate_frequency_crossings
    from bitscope.capture import TraceStatus
    from bitscope.generator import Waveform

    plan = scope.generate(50000.0, waveform=Waveform.SINE, min_samples=20)
    try:
        # 4000 samples over 0.4 ms selects AnalogShot at ticks 4. A level far
        # above the 0..3.3 V signal clamps to full scale and never fires.
        trace = scope.capture(
            channels=(loopback_channel,),
            duration_s=0.4e-3,
            samples=4000,
            volts=(-1.0, 4.5),
            trigger_level_v=50.0,
            timeout_s=0.05,
        )[loopback_channel]
    finally:
        scope.stop_generator()

    assert trace.cause is TraceStatus.Auto
    assert trace.uniformly_sampled
    clock = scope.model["primary_clock_rate_hz"]
    assert trace.sample_rate_hz == pytest.approx(clock / 8, rel=1e-6)
    volts, rate = trace.uniform_span()
    assert len(volts) == len(trace.volts)
    measured = estimate_frequency_crossings(volts, rate)
    assert measured == pytest.approx(plan.actual_frequency_hz, rel=0.02)


def test_both_channels_report_the_same_voltage_for_one_source(scope, both_grounded):
    """One source must read the same on both channels.

    The check this whole change exists for. Whatever each channel's own gain
    turns out to be, a single source has one voltage. Substitution measured the
    two channels within 0.08% on 2026-09-20; this holds that on every run.
    Ground is used as the shared source, so no jumper moves between the two
    readings and nothing can drift between them.
    """
    traces = scope.capture(
        channels=("A", "B"),
        duration_s=2e-3,
        samples=1000,
        volts=(-1.0, 4.5),
        timeout_s=0.3,
    )
    a, b = traces["A"].mean_v, traces["B"].mean_v
    assert abs(a - b) < 0.05, (
        f"grounded channels disagree by {abs(a - b) * 1000:.1f} mV; "
        "one channel's correction is wrong"
    )


def test_a_grounded_channel_reads_zero_on_both_channels(scope, both_grounded):
    """A grounded input reads zero on each channel, not only on one.

    Each channel's offset comes from its own grounded reading, so each must
    read zero when grounded --- not merely the one the shared calibration was
    originally fitted from.
    """
    traces = scope.capture(
        channels=("A", "B"),
        duration_s=2e-3,
        samples=1000,
        volts=(-1.0, 4.5),
        timeout_s=0.3,
    )
    for name in ("A", "B"):
        assert abs(traces[name].mean_v) < 0.05, (
            f"grounded channel {name} reads {traces[name].mean_v:+.4f} V"
        )


def test_stopping_the_generator_silences_the_pin(device, loopback_channel):
    """Measure the pin, do not trust the flag.

    ``stop_waveform`` cleared ``KitchenSinkB`` and called ``U``, and for a long
    time nothing checked what that achieved: the clock generator kept clocking
    the buffer out and the output continued at full amplitude. Every test
    asserted the driver's own bookkeeping instead of the signal. See JOURNAL
    C-17.
    """
    from bitscope.generator import start_waveform, stop_waveform

    start_waveform(device, 1000.0)
    try:
        loud = _grab(device, loopback_channel)
        span = max(loud.samples) - min(loud.samples)
        assert span > loud.full_scale * 0.05, "the generator never started"
    finally:
        stop_waveform(device)

    quiet = _grab(device, loopback_channel)
    span = max(quiet.samples) - min(quiet.samples)
    assert span < loud.full_scale * 0.01, (
        f"the pin is still driven after stop_waveform: {span} counts "
        f"peak-to-peak against {max(loud.samples) - min(loud.samples)} while running"
    )


def test_the_generator_can_be_restarted_after_being_stopped(device, loopback_channel):
    """Whatever stops the generator must not leave it unable to start again."""
    from bitscope.generator import start_waveform, stop_waveform

    start_waveform(device, 1000.0)
    stop_waveform(device)
    start_waveform(device, 2000.0)
    try:
        again = _grab(device, loopback_channel)
        span = max(again.samples) - min(again.samples)
        assert span > again.full_scale * 0.05, "the generator did not restart"
    finally:
        stop_waveform(device)


def test_closing_stops_the_generator(port, loopback_channel):
    """A pin must not be left driven after the instrument is closed.

    Reopening to measure, rather than believing ``generator_running``: register
    state is volatile RAM that survives the host disconnect, so a pin left
    driven stays driven into the next session.
    """
    from bitscope.scope import Scope

    instrument = Scope(port)
    instrument.generate(1000.0)
    assert instrument.generator_running
    instrument.close()
    assert not instrument.generator_running

    reopened = Scope(port)
    try:
        trace = reopened.capture(
            channels=(loopback_channel,), duration_s=4e-3, samples=1000, volts=(-1.0, 4.5)
        )[loopback_channel]
        assert trace.peak_to_peak_v < 0.1, (
            f"{trace.peak_to_peak_v:.3f} V p-p still on the pin in a new session; "
            "closing did not actually stop the generator"
        )
    finally:
        reopened.close()


def test_the_context_manager_closes(port, loopback_channel):
    from bitscope.scope import Scope

    with Scope(port) as instrument:
        instrument.generate(1000.0)
        trace = instrument.capture(channels=(loopback_channel,), duration_s=4e-3)[
            loopback_channel
        ]
    assert len(trace) > 0
    assert not instrument.generator_running


# -- logic capture (Phase 9) ---------------------------------------------------
#
# Needs --logic-bench: generator through 1 kohm to L0, +3.3 V through 1 kohm
# each to L1 and L6, the other inputs open. Facts relied on are in
# ARCHITECTURE, "Logic capture, measured".


@pytest.fixture
def square_on_l0(scope, logic_bench):
    """Run a 5 kHz, 0 to 3.3 V square on the generator for one test."""
    from bitscope.generator import Waveform

    plan = scope.generate(5000.0, Waveform.SQUARE, 0.0, 3.3, min_samples=8)
    try:
        yield plan.actual_frequency_hz
    finally:
        scope.stop_generator()


def _rising_edges(levels):
    import numpy as np

    return np.flatnonzero(np.diff(levels.astype(int)) == 1) + 1


def _edge_near(levels, index, rising=True):
    import numpy as np

    hits = np.flatnonzero(np.diff(levels.astype(int)) == (1 if rising else -1)) + 1
    return int(hits[np.argmin(np.abs(hits - index))])


def test_the_static_logic_pins_read_as_wired(scope, logic_bench, request):
    """L1 and L6 tied high, the rest open --- except L4 under --uart-bench.

    With the UART fixture wired, L4 carries the Uno's TX, which idles high.
    """
    uno_on_l4 = request.config.getoption("--uart-bench") is not None
    if uno_on_l4:
        # Fails with the upload command if the Uno is not running the sketch,
        # rather than letting L4 read as a misleading wiring fault.
        request.getfixturevalue("uart_burst")
    trace = scope.capture_logic(timeout_s=0.02)
    for name in ("L1", "L6", *(("L4",) if uno_on_l4 else ())):
        assert trace.pin(name).all(), f"{name} should be high but read low somewhere"
    for name in ("L2", "L3", "L5", "L7", *(() if uno_on_l4 else ("L4",))):
        assert not trace.pin(name).any(), f"{name} is open but read high somewhere"


@pytest.mark.parametrize("falling", [False, True])
def test_an_l0_trigger_puts_the_edge_at_the_trigger_index(scope, square_on_l0, falling):
    """The edge lands at trigger_index to within the +/-1 sample measured."""
    from bitscope.capture import TraceStatus

    trace = scope.capture_logic(trigger="L0", trigger_falling=falling, timeout_s=0.2)
    assert trace.cause is TraceStatus.Done
    edge = _edge_near(trace.pin("L0"), trace.trigger_index, rising=not falling)
    assert abs(edge - trace.trigger_index) <= 1
    assert trace.seconds[trace.trigger_index] == 0.0


def test_a_pattern_with_the_static_pins_triggers_and_a_contrary_one_times_out(
    scope, square_on_l0
):
    from bitscope.capture import TraceStatus

    agrees = scope.capture_logic(trigger={"L0": 1, "L1": 1}, timeout_s=0.1)
    assert agrees.cause is TraceStatus.Done
    contrary = scope.capture_logic(trigger={"L0": 1, "L1": 0}, timeout_s=0.1)
    assert contrary.cause is TraceStatus.Auto
    assert not contrary.triggered


@pytest.mark.parametrize(
    ("duration_s", "samples", "awg_hz"),
    [(4e-3, 4000, 5000.0), (2e-4, 4000, 50000.0)],  # Logic 1 MSa/s; LogicShot 20 MSa/s
)
def test_l0_frequency_is_right_in_logic_and_in_triggered_logic_shot(
    scope, logic_bench, duration_s, samples, awg_hz
):
    from bitscope.capture import TraceStatus
    from bitscope.generator import Waveform

    plan = scope.generate(awg_hz, Waveform.SQUARE, 0.0, 3.3, min_samples=8)
    try:
        trace = scope.capture_logic(
            trigger="L0", duration_s=duration_s, samples=samples, timeout_s=0.2
        )
    finally:
        scope.stop_generator()
    assert trace.cause is TraceStatus.Done
    span, rate = trace.uniform_span()
    rising = _rising_edges((span >> 0) & 1)
    assert rising.size >= 3
    measured = rate * (rising.size - 1) / (rising[-1] - rising[0])
    assert measured == pytest.approx(plan.actual_frequency_hz, rel=0.02)


@pytest.mark.parametrize(("idle_s", "fires"), [(150e-6, False), (50e-6, True)])
def test_the_idle_qualifier_against_l0s_half_period(scope, square_on_l0, idle_s, fires):
    """L0 is low for ~100 us per period: 150 us of idle never comes, 50 us does."""
    trace = scope.capture_logic(trigger="L0", trigger_idle_s=idle_s, timeout_s=0.1)
    assert trace.triggered is fires


def test_repeated_captures_honour_the_hold_off(scope, square_on_l0):
    import itertools
    import time

    triggers = []
    for trace in scope.capture_logic_repeatedly(
        holdoff_s=0.3, count=3, trigger="L0", timeout_s=0.2
    ):
        assert trace.triggered
        triggers.append(time.monotonic() - float(trace.seconds[-1]))
    gaps = [b - a for a, b in itertools.pairwise(triggers)]
    # -20 ms: the trigger time is estimated through the 16 ms latency timer.
    assert all(gap >= 0.3 - 0.02 for gap in gaps), gaps
    # And not much more: the window, one late status reply, one re-arm, and at
    # most one 200 us period of L0 waiting for the next edge.
    assert all(gap <= 0.3 + 0.15 for gap in gaps), gaps


def test_a_pattern_already_true_when_armed_never_fires(scope, logic_bench):
    """An edge, not a level: L1 is tied high, so "L1 becomes 1" never happens."""
    from bitscope.capture import TraceStatus

    trace = scope.capture_logic(trigger={"L1": 1}, timeout_s=0.1)
    assert trace.cause is TraceStatus.Auto
    assert not trace.triggered


def test_the_logic_shot_time_axis_switches_rate_where_the_device_does(scope, logic_bench):
    """The generator period straddling the rate switch must come out right.

    LogicShot samples the trigger filter at 10 MSa/s and changes rate after it
    (measured 2026-12-19). With the switch put at the edge instead, that period
    reads 4 x (100 - 25) ns = 0.3 us wrong. Only the straddling period is used:
    the generator's edges jitter by ~1-2 us at some frequencies and glitch now
    and then at 50 kHz (ARCHITECTURE, "Logic capture, measured"), so a whole-
    record grid would test the generator, not the axis.
    """
    import numpy as np

    from bitscope.capture import TraceStatus
    from bitscope.generator import Waveform
    from bitscope.scope import time_axis

    plan = scope.generate(50000.0, Waveform.SQUARE, 0.0, 3.3, min_samples=8)
    try:
        # 1 tick: 40 MSa/s after the switch, 10 MSa/s before it.
        trace = scope.capture_logic(
            trigger="L0",
            duration_s=4000 / 40e6,
            samples=4000,
            trigger_position=0.5,
            timeout_s=0.2,
        )
    finally:
        scope.stop_generator()
    assert trace.cause is TraceStatus.Done
    switch = trace.rate_switch_index
    assert switch == trace.trigger_index + 4
    rising = _rising_edges(trace.pin("L0"))
    before = rising[rising <= switch].max()
    after = rising[rising > switch].min()
    period_s = 1.0 / plan.actual_frequency_hz

    def straddling_error_s(seconds):
        return abs(float(seconds[after] - seconds[before]) - period_s)

    assert straddling_error_s(trace.seconds) < 0.15e-6
    wrong = time_axis(
        len(trace), trace.trigger_index, trace.sample_rate_hz, trace.pre_trigger_sample_rate_hz
    )
    assert straddling_error_s(wrong) > 0.15e-6, "the check cannot see the switch"
    assert np.all(np.diff(trace.seconds) > 0)


# -- UART decoding against the Uno fixture (Phase 9) -------------------------
#
# Needs --uart-bench=<uno port>: bench/arduino/uart_burst, D1 -> 1 kohm -> L4.


def _uno_burst(scope, uno, baud, config, first, count):
    """Capture one burst with the documented recipe; return the trace and its frames."""
    from bitscope.uart import decode_uart

    parity = "even" if config == "8E1" else "none"
    stop_bits = 2 if config == "8N2" else 1
    frame_bits = 1 + 8 + (parity != "none") + stop_bits
    uno.send(baud, config, first, count, delay_ms=150)
    trace = scope.capture_logic(
        trigger="L4",
        trigger_falling=True,
        trigger_idle_s=2 * frame_bits / baud,
        trigger_position=0.02,
        duration_s=12000 / (10 * baud),
        samples=12000,
        timeout_s=0.25,
    )
    uno.wait_done()
    frames = decode_uart(trace, "L4", baud, parity=parity, stop_bits=stop_bits)
    # The sketch's own "DONE" reply follows the burst on the same pin.
    return trace, frames[:count]


@pytest.mark.parametrize(
    ("baud", "config"),
    [(b, "8N1") for b in (9600, 19200, 38400, 57600, 115200)]
    + [(b, c) for c in ("8E1", "8N2") for b in (9600, 115200)],
)
def test_the_uno_burst_decodes_exactly(scope, uart_burst, baud, config):
    from bitscope.capture import TraceStatus
    from bitscope.uart import frames_to_bytes

    trace, frames = _uno_burst(scope, uart_burst, baud, config, first=0x20, count=64)
    assert trace.cause is TraceStatus.Done
    assert frames_to_bytes(frames) == bytes(range(0x20, 0x60))
    assert not any(f.parity_error or f.framing_error for f in frames)


def test_the_recipe_locks_onto_the_first_byte(scope, uart_burst):
    from bitscope.uart import frames_to_bytes

    trace, frames = _uno_burst(scope, uart_burst, 115200, "8N1", first=0x41, count=8)
    assert frames_to_bytes(frames) == b"ABCDEFGH"
    assert abs(frames[0].start_index - trace.trigger_index) <= 1
    assert frames[0].start_s == pytest.approx(0.0, abs=2 / trace.sample_rate_hz)


def test_the_full_byte_range_crosses_the_wire(scope, uart_burst):
    from bitscope.uart import frames_to_bytes

    received = b""
    for first in range(0, 256, 64):  # ~100 frames fit one record at 10 per bit
        _trace, frames = _uno_burst(scope, uart_burst, 115200, "8N1", first=first, count=64)
        received += frames_to_bytes(frames)
    assert received == bytes(range(256))


def test_an_exported_uno_burst_decodes_after_reading_back(scope, uart_burst):
    """A real capture survives VCD: read back, rebuilt and decoded, it gives the bytes sent."""
    import numpy as np

    from bitscope.scope import LogicTrace
    from bitscope.uart import decode_uart, frames_to_bytes
    from bitscope.vcd import to_vcd
    from tests.vcd_reader import read_vcd

    trace, _frames = _uno_burst(scope, uart_burst, 115200, "8N1", first=0x20, count=64)
    vcd = read_vcd(to_vcd(trace, names={"L4": "uno_tx"}))
    ticks = np.round((trace.seconds - trace.seconds[0]) / vcd.unit_s).astype(int)
    line = np.array([vcd.level("uno_tx", int(t)) for t in ticks], dtype=np.uint8)
    rebuilt = LogicTrace(
        samples=line << 4,
        seconds=trace.seconds,
        sample_rate_hz=trace.sample_rate_hz,
        trigger_index=trace.trigger_index,
        cause=trace.cause,
        pre_trigger_sample_rate_hz=trace.pre_trigger_sample_rate_hz,
        rate_switch_index=trace.rate_switch_index,
    )
    frames = decode_uart(rebuilt, "L4", 115200)[:64]
    assert frames_to_bytes(frames) == bytes(range(0x20, 0x60))


# -- mixed analog and logic ---------------------------------------------------
# Needs --mixed-bench on top of --logic-bench and --uart-bench: the generator
# on CHA (directly) and L0 (1 kohm), +3.3 V on L1 and L6, the Uno's TX on L4
# and CHB through separate 1 kohm resistors. Facts relied on are in
# ARCHITECTURE, "Mixed capture, measured".

#: (channels, ticks) covering every mixed mode; samples are logic samples.
MIXED_MODES = [
    (("B",), 40),  # Mixed
    (("B",), 11),  # MixedFast
    (("B",), 2),  # MixedShot
    (("A", "B"), 24),  # MixedChop
    (("A", "B"), 8),  # MixedFastChop
    (("A", "B"), 4),  # MixedShotChop
]


def _crossing_times(seconds, signal, threshold, falling):
    import numpy as np

    high = np.asarray(signal) >= threshold
    step = np.diff(high.astype(int))
    index = np.flatnonzero(step == (-1 if falling else 1)) + 1
    return np.asarray(seconds)[index]


def _nearest_offsets(t_a, t_b):
    """For each time in ``t_b``, the signed offset of the nearest time in ``t_a``."""
    import numpy as np

    if not len(t_a) or not len(t_b):
        return np.array([])
    d = np.asarray(t_a)[None, :] - np.asarray(t_b)[:, None]
    return d[np.arange(len(t_b)), np.abs(d).argmin(axis=1)]


def _mixed_uno_burst(scope, uno, channels, ticks, trigger, samples=6000, **kwargs):
    uno.send(115200, "8N1", 0x20, 64, delay_ms=150)
    trace = scope.capture_mixed(
        channels=channels,
        duration_s=samples * ticks / 40e6,
        samples=samples,
        trigger=trigger,
        trigger_position=0.05,
        timeout_s=0.25,
        **kwargs,
    )
    uno.wait_done()
    return trace


def test_mixed_channels_and_pins_read_as_wired(scope, mixed_bench, uart_burst, square_on_l0):
    trace = scope.capture_mixed(duration_s=4000 * 24 / 40e6, samples=4000, timeout_s=0.05)
    a, b = trace.analog["A"].volts, trace.analog["B"].volts
    assert a.max() - a.min() > 2.5, "CHA should carry the 0 to 3.3 V square"
    assert b.min() > 4.0, "CHB should sit at the Uno's idle-high TX, about 5 V"
    for name in ("L1", "L4", "L6"):
        assert trace.logic.pin(name).all(), f"{name} should be high"
    for name in ("L2", "L3", "L5", "L7"):
        assert not trace.logic.pin(name).any(), f"{name} is open but read high"
    assert trace.logic.pin("L0").any() and not trace.logic.pin("L0").all()


@pytest.mark.parametrize("trigger", ["A", "L0"])
def test_a_mixed_trigger_on_the_generator_lands_on_its_edge(
    scope, mixed_bench, square_on_l0, trigger
):
    """CHA (comparator) and L0 (pattern) both fire, with the edge at t = 0."""
    from bitscope.capture import TraceStatus

    kwargs = {"trigger_level_v": 1.65} if trigger == "A" else {}
    trace = scope.capture_mixed(
        duration_s=4000 * 24 / 40e6,
        samples=4000,
        trigger=trigger,
        trigger_position=0.5,
        timeout_s=0.2,
        **kwargs,
    )
    assert trace.cause is TraceStatus.Done
    logic_period = 1 / trace.logic.sample_rate_hz
    l0 = _crossing_times(trace.logic.seconds, trace.logic.pin("L0"), 0.5, falling=False)
    cha = _crossing_times(trace.analog["A"].seconds, trace.analog["A"].volts, 1.65, False)
    # L0's edge is fast; CHA's is the generator's slow one through the comparator.
    assert abs(l0[abs(l0).argmin()]) <= 2 * logic_period
    assert abs(cha[abs(cha).argmin()]) <= 4 * logic_period


@pytest.mark.parametrize(("channels", "ticks"), [(("B",), 40), (("A", "B"), 15)])
def test_a_chb_trigger_lands_on_the_start_bit_with_l6_high(
    scope, mixed_bench, uart_burst, channels, ticks
):
    """The CHB comparator fires; L6, tied high, shares its trigger bit and must not matter."""
    from bitscope.capture import TraceStatus

    trace = _mixed_uno_burst(
        scope, uart_burst, channels, ticks, "B", trigger_falling=True, trigger_level_v=2.5
    )
    assert trace.cause is TraceStatus.Done
    logic_period = 1 / trace.logic.sample_rate_hz
    l4 = _crossing_times(trace.logic.seconds, trace.logic.pin("L4"), 0.5, falling=True)
    assert abs(l4[abs(l4).argmin()]) <= 2 * logic_period


@pytest.mark.parametrize(("channels", "ticks"), MIXED_MODES)
def test_mixed_chb_and_l4_edges_line_up(scope, mixed_bench, uart_burst, channels, ticks):
    """The same UART edge on CHB and L4, within the measured lag's +/-1 sample."""
    import numpy as np

    trace = _mixed_uno_burst(
        scope, uart_burst, channels, ticks, "L4", trigger_falling=True, trigger_idle_s=2e-4
    )
    assert trace.logic.triggered
    logic_period = 1 / trace.logic.sample_rate_hz
    chb = trace.analog["B"]
    offsets = np.concatenate(
        [
            _nearest_offsets(
                _crossing_times(chb.seconds, chb.volts, 2.5, falling),
                _crossing_times(trace.logic.seconds, trace.logic.pin("L4"), 0.5, falling),
            )
            for falling in (True, False)
        ]
    )
    offsets = offsets[np.abs(offsets) < 20 * logic_period]
    assert offsets.size >= 6, "too few UART edges in the capture to compare"
    assert abs(np.median(offsets)) <= 1.5 * logic_period


def test_mixed_uart_agrees_between_chb_and_l4(scope, mixed_bench, uart_burst):
    import numpy as np

    from bitscope.scope import LogicTrace
    from bitscope.uart import decode_uart, frames_to_bytes

    trace = _mixed_uno_burst(
        scope, uart_burst, ("A", "B"), 15, "L4", trigger_falling=True, trigger_idle_s=2e-4
    )
    sent = bytes(range(0x20, 0x60))
    from_l4 = frames_to_bytes(decode_uart(trace.logic, "L4", 115200))
    chb = trace.analog["B"]
    as_logic = LogicTrace(
        samples=((chb.volts > 2.5).astype(np.uint8) << 4),
        seconds=chb.seconds,
        sample_rate_hz=chb.sample_rate_hz,
        trigger_index=chb.trigger_index,
        cause=chb.cause,
    )
    from_chb = frames_to_bytes(decode_uart(as_logic, "L4", 115200))
    # The window holds the first ~30 bytes of the burst.
    assert from_l4[:16] == sent[:16]
    assert from_chb[:16] == sent[:16]


@pytest.mark.parametrize("duration_s", [4000 * 24 / 40e6, 0.05])  # unprescaled, prescaled
def test_mixed_entry_never_transposes(scope, mixed_bench, uart_burst, square_on_l0, duration_s):
    """After logic or one-channel mixed, the warm-up keeps CHA and CHB in place.

    The warm-up is a short unprescaled capture whatever the caller asks for,
    so the prescaled case checks that it still settles a slow capture.
    """
    for trial in range(20):
        if trial % 2:
            scope.capture_logic(timeout_s=0.02)
        else:
            scope.capture_mixed(channels=("A",), duration_s=2e-3, samples=2000, timeout_s=0.02)
        trace = scope.capture_mixed(duration_s=duration_s, samples=4000, timeout_s=0.1)
        a, b = trace.analog["A"].volts, trace.analog["B"].volts
        assert a.max() - a.min() > 2.5 and b.min() > 4.0, f"swapped on trial {trial}"


def test_l6_and_l7_are_pins_under_a_logic_trigger_and_withheld_under_an_analog_one(
    scope, mixed_bench, uart_burst, square_on_l0
):
    """An analog trigger puts the comparators in bits 6 and 7 (2026-12-20).

    With the UART busy on CHB and the square on CHA, both would show.
    """
    trace = _mixed_uno_burst(
        scope, uart_burst, ("A", "B"), 15, "L4", trigger_falling=True, trigger_idle_s=2e-4
    )
    assert trace.logic.unavailable_pins == ()
    assert trace.logic.pin("L6").all(), "L6 is tied high"
    assert not trace.logic.pin("L7").any(), "L7 is open"
    trace = _mixed_uno_burst(
        scope, uart_burst, ("A", "B"), 15, "B", trigger_falling=True, trigger_level_v=2.5
    )
    assert trace.logic.unavailable_pins == ("L6", "L7")


# -- dual-channel analog entry (C-13, C-47) ------------------------------------
# On the mixed bench: CHA carries the generator's square, CHB the Uno's TX,
# which idles high --- so swapped channels show at once.


@pytest.mark.parametrize(
    ("duration_s", "mode"),
    [(2000 * 20 / 40e6, "AnalogChop"), (2000 * 100 / 40e6, "MacroChop")],
)
def test_dual_analog_entry_never_transposes(
    scope, mixed_bench, uart_burst, square_on_l0, duration_s, mode
):
    """MacroChop swapped 16 of 30 entries with no warm-up (2026-12-20)."""
    for trial in range(20):
        scope.capture(("A",), duration_s=1e-3, samples=1000, timeout_s=0.02)
        traces = scope.capture(("A", "B"), duration_s=duration_s, samples=2000, timeout_s=0.05)
        a, b = traces["A"].volts, traces["B"].volts
        assert a.max() - a.min() > 2.5 and b.min() > 4.0, f"{mode} swapped on trial {trial}"


def test_a_dual_entry_catches_a_one_shot_burst(scope, mixed_bench, uart_burst):
    """The warm-up runs free, so it cannot consume the caller's one event (C-47)."""
    from bitscope.capture import TraceStatus

    scope.capture(("A",), duration_s=1e-3, samples=1000, timeout_s=0.02)
    uart_burst.send(115200, "8N1", 0x20, 64, delay_ms=150)
    traces = scope.capture(
        ("A", "B"),
        duration_s=2000 * 100 / 40e6,
        samples=2000,
        trigger="B",
        trigger_falling=True,
        trigger_level_v=2.5,
        trigger_position=0.1,
        timeout_s=0.25,
    )
    uart_burst.wait_done()
    assert traces.cause is TraceStatus.Done
    assert traces["B"].volts.min() < 1.0, "CHB should show the burst's low bits"
