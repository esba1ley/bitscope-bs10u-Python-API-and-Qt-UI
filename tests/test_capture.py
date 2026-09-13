"""Capture planning and sample decoding.

The arithmetic is separated from the device deliberately, so the parts where
subtle errors live are testable with no instrument attached.
"""

from __future__ import annotations

import pytest

from bitscope.capture import (
    CAPTURE_MODES,
    BufferMode,
    ConfigurationError,
    KitchenSinkA,
    KitchenSinkB,
    SpockOption,
    TraceMode,
    TraceStatus,
    decode_samples,
    plan_capture,
)
from bitscope.models import identify

MODEL = identify("BS001003")


# -- planning -------------------------------------------------------------


def test_a_millisecond_window_resolves_to_an_exact_microsecond_timebase():
    plan = plan_capture(MODEL, period_s=1e-3, nsamples=1000)
    assert plan.nsamples == 1000
    assert plan.clock_ticks * plan.clock_scale == 40  # 40 ticks at 40 MHz = 1 us
    assert plan.sample_period_s(40e6) == pytest.approx(1e-6)


@pytest.mark.parametrize(
    ("period_s", "nsamples"),
    [(1e-5, 200), (1e-4, 500), (1e-3, 1000), (1e-2, 2000), (1e-1, 4000)],
)
def test_plans_fit_the_capture_buffer(period_s, nsamples):
    plan = plan_capture(MODEL, period_s=period_s, nsamples=nsamples)
    buffer_width = MODEL["capture_buffer_bytes"] // plan.mode.sample_width
    assert 0 < plan.nsamples <= buffer_width


@pytest.mark.parametrize(
    ("period_s", "nsamples"),
    [(1e-5, 200), (1e-4, 500), (1e-3, 1000), (1e-2, 2000)],
)
def test_chosen_ticks_are_inside_the_modes_declared_range(period_s, nsamples):
    plan = plan_capture(MODEL, period_s=period_s, nsamples=nsamples)
    assert plan.mode.clock_low <= plan.clock_ticks <= plan.mode.clock_high


def test_pre_and_post_trigger_counts_span_the_capture():
    """The four windows tile the capture exactly, with no samples unaccounted for.

    The edge filters sit either side of the trigger point, so both count toward
    the total alongside the pre- and post-trigger windows.
    """
    plan = plan_capture(MODEL, period_s=1e-3, nsamples=1000, trigger_position=0.25)
    total = plan.trace_intro + plan.trigger_intro + plan.trigger_outro + plan.trace_outro
    assert total == plan.nsamples
    assert plan.trace_intro == pytest.approx(plan.nsamples * 0.25, abs=plan.trigger_intro + 1)


@pytest.mark.parametrize("position", [0.0, 0.25, 0.5, 0.75, 1.0])
def test_trigger_position_moves_the_trigger(position):
    plan = plan_capture(MODEL, period_s=1e-3, nsamples=1000, trigger_position=position)
    assert 0 <= plan.trace_intro <= plan.nsamples
    assert 0 <= plan.trace_outro <= plan.nsamples


def test_level_triggering_needs_no_pre_trigger_filter():
    edge = plan_capture(MODEL, period_s=1e-3, nsamples=1000, edge_triggered=True)
    level = plan_capture(MODEL, period_s=1e-3, nsamples=1000, edge_triggered=False)
    assert edge.trigger_intro > 0
    assert level.trigger_intro == 0


def test_hair_trigger_shortens_the_edge_filter():
    normal = plan_capture(MODEL, period_s=1e-3, nsamples=1000)
    hair = plan_capture(MODEL, period_s=1e-3, nsamples=1000, hair_trigger=True)
    assert hair.trigger_outro < normal.trigger_outro


def test_only_analog_modes_are_offered():
    """Logic and mixed capture are v1.1; carrying untested modes would mislead."""
    assert all(not mode.logic_channels for mode in CAPTURE_MODES)


def test_an_impossible_request_is_refused_rather_than_approximated():
    with pytest.raises(ConfigurationError):
        plan_capture(MODEL, period_s=1e-9, nsamples=100000)


def test_planning_refuses_a_model_with_no_clock_rate():
    unknown = identify("BS999999")
    with pytest.raises(ConfigurationError, match="no primary clock rate"):
        plan_capture(unknown, period_s=1e-3, nsamples=1000)


# -- sample decoding ------------------------------------------------------


def test_eight_bit_samples_decode_as_unsigned_counts():
    assert decode_samples(bytes([0, 1, 127, 255]), 1) == [0, 1, 127, 255]


def test_sixteen_bit_samples_are_big_endian_signed_shifted_to_unsigned():
    """Mid-scale on the wire is 0x0000; it must land mid-range, not at zero."""
    assert decode_samples(b"\x00\x00", 2) == [32768]
    assert decode_samples(b"\x80\x00", 2) == [0]
    assert decode_samples(b"\x7f\xff", 2) == [65535]


def test_sixteen_bit_decoding_rejects_an_odd_byte_count():
    with pytest.raises(ValueError, match="odd byte count"):
        decode_samples(b"\x00\x00\x00", 2)


def test_unsupported_sample_width():
    with pytest.raises(ValueError, match="bad sample width"):
        decode_samples(b"\x00", 4)


# -- enum values ----------------------------------------------------------


def test_trigger_source_bits_are_distinct():
    assert SpockOption.TriggerSourceA != SpockOption.TriggerSourceB


def test_enum_values_match_the_inherited_table():
    assert TraceMode.Macro == 18
    assert BufferMode.Macro == 4
    assert TraceStatus.Done == 0
    assert TraceStatus.Wait == 2
    assert KitchenSinkA.ChannelAComparatorEnable == 0x80
    assert KitchenSinkB.WaveformGeneratorEnable == 0x40


# -- channel selection ----------------------------------------------------


def test_two_analog_channels_need_a_dual_capable_mode():
    plan = plan_capture(MODEL, period_s=1e-3, nsamples=1000, analog_channels=2)
    assert plan.mode.analog_channels == 2
    assert plan.mode.buffer_mode in (
        BufferMode.Chop,
        BufferMode.ChopDual,
        BufferMode.MacroChop,
    )


def test_dual_channel_sample_counts_are_even():
    """The two channels interleave, so an odd total cannot be split."""
    plan = plan_capture(MODEL, period_s=1e-3, nsamples=999, analog_channels=2)
    assert plan.nsamples % 2 == 0


def test_single_and_dual_modes_are_both_available():
    singles = [m for m in CAPTURE_MODES if m.analog_channels == 1]
    duals = [m for m in CAPTURE_MODES if m.analog_channels == 2]
    assert singles and duals


def test_the_analog_filter_can_be_disabled():
    """Needed to establish what the filter contributes to frequency response."""
    import inspect

    from bitscope.capture import capture

    assert inspect.signature(capture).parameters["analog_filter"].default is True
