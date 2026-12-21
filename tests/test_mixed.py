"""Mixed analog-and-logic capture, against the fake link.

The register encodings, dump layout, lag and warm-up rule under test were
measured on unit 1; ARCHITECTURE, "Mixed capture, measured", has the evidence.
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from bitscope.capture import (
    KitchenSinkA,
    SpockOption,
    TraceMode,
    TraceStatus,
)
from bitscope.models import identify

MODEL = identify("BS001003")
CLOCK_HZ = MODEL.get("primary_clock_rate_hz")

#: A slow two-channel request: MixedChop at 24 ticks.
SLOW = dict(channels=("A", "B"), period_s=4000 * 24 / 40e6, nsamples=4000)


def _setup(**request):
    from bitscope.capture import _mixed_setup

    full = dict(
        channels=("A", "B"),
        period_s=SLOW["period_s"],
        nsamples=SLOW["nsamples"],
        trigger=None,
        trigger_level=0.5,
        trigger_falling=False,
        trigger_position=0.25,
        trigger_idle_s=None,
        timeout_s=0.1,
        converter_lo=None,
        converter_hi=None,
        awg_running=False,
    )
    full.update(request)
    return _mixed_setup(MODEL, **full)


def _run(script_kwargs=None, **request):
    from bitscope.capture import capture_mixed
    from tests.conftest import script_mixed_capture, vm_from_script

    script_kwargs = dict(script_kwargs or {})
    script_kwargs.setdefault("analog_samples", {"A": [0x10], "B": [0x20]})
    script_kwargs.setdefault("logic_samples", [0x55])
    channels = request.get("channels", ("A", "B"))
    full = dict(SLOW, **request)
    full.setdefault("timeout_s", 0.1)
    if len(channels) == 2:
        script_kwargs.setdefault("captures", 2)
    vm, link = vm_from_script(script_mixed_capture(**script_kwargs, **full))
    result = capture_mixed(vm, **full)
    assert link.exhausted
    return vm, result


# -- register encoding --------------------------------------------------------


@pytest.mark.parametrize(
    ("channel", "logic", "source", "comparator"),
    [
        ("A", 0x80, SpockOption.TriggerSourceA, KitchenSinkA.ChannelAComparatorEnable),
        ("B", 0x40, SpockOption.TriggerSourceB, KitchenSinkA.ChannelBComparatorEnable),
    ],
)
@pytest.mark.parametrize("falling", [False, True])
def test_mixed_analog_trigger_registers(channel, logic, source, comparator, falling):
    plan, registers, kind = _setup(trigger=channel, trigger_falling=falling)
    assert kind == "analog"
    assert plan.mode.trace_mode is TraceMode.MixedChop
    expected_spock = SpockOption.TriggerTypeHardwareComparator | source
    if falling:
        expected_spock |= SpockOption.TriggerInvert
    assert registers["SpockOption"] == expected_spock
    assert registers["TriggerLogic"] == logic
    assert registers["TriggerMask"] == 0xFF ^ logic
    assert registers["KitchenSinkA"] == comparator
    assert registers["AnalogEnable"] == 0x03
    assert registers["DigitalEnable"] == 0xFF


def test_mixed_logic_trigger_uses_the_comparator_trigger_type():
    """Measured: with SpockOption 0 ("sampled analog") a pattern never fires."""
    _plan, registers, kind = _setup(trigger="L0")
    assert kind == "logic"
    assert registers["SpockOption"] == SpockOption.TriggerTypeHardwareComparator
    assert registers["TriggerLogic"] == 0x01
    assert registers["TriggerMask"] == 0xFE
    assert registers["KitchenSinkA"] == 0


def test_mixed_logic_patterns_encode_like_capture_logic():
    _plan, registers, _kind = _setup(trigger={"L0": 1, "L2": 0})
    assert (registers["TriggerLogic"], registers["TriggerMask"]) == (0x01, 0xFA)
    _plan, registers, _kind = _setup(trigger="L3", trigger_falling=True)
    assert (registers["TriggerLogic"], registers["TriggerMask"]) == (0x00, 0xF7)


@pytest.mark.parametrize("trigger", ["L6", "l7", {"L6": 1}, {"L0": 1, "L7": 0}])
def test_l6_l7_triggers_are_refused_in_mixed_mode(trigger):
    """Bits 6 and 7 are the comparators in mixed modes (bench owner, 2026-12-19)."""
    with pytest.raises(ValueError, match="L6 and L7"):
        _setup(trigger=trigger)


def test_idle_with_an_analog_trigger_is_refused():
    with pytest.raises(ValueError, match="trigger_idle_s"):
        _setup(trigger="A", trigger_idle_s=1e-3)


def test_an_analog_trigger_must_be_a_captured_channel():
    with pytest.raises(ValueError, match="'B'"):
        _setup(channels=("A",), trigger="B")


def test_free_run_compares_nothing_and_needs_a_timeout():
    plan, registers, kind = _setup(trigger=None, trigger_position=0.5)
    assert kind == "none"
    assert registers["TriggerMask"] == 0xFF
    assert registers["KitchenSinkA"] == 0
    assert registers["Timeout"] > 0
    assert plan.trace_intro == _setup(trigger=None, trigger_position=0.0)[0].trace_intro
    with pytest.raises(ValueError, match="timeout"):
        _setup(trigger=None, timeout_s=None)


@pytest.mark.parametrize("channels", [(), ("C",), ("A", "a")])
def test_bad_channel_lists_are_refused(channels):
    with pytest.raises(ValueError):
        _setup(channels=channels)


# -- capture, dumps and time bases --------------------------------------------


def test_mixed_dumps_each_slot():
    _vm, result = _run(trigger="A")
    assert result.analog.channels == ["A", "B"]
    assert set(result.analog["A"].samples) == {0x10}
    assert set(result.analog["B"].samples) == {0x20}
    assert set(result.logic.samples) == {0x55}
    assert len(result.analog["A"].samples) == len(result.analog["B"].samples) == 2000
    assert len(result.logic.samples) == 4000
    assert result.cause is TraceStatus.Done


def test_a_wrapping_dump_uses_the_6144_sample_ring():
    """The script wraps at 6144; a driver wrapping at 12288 fails against it."""
    _run(dict(address=101), trigger="A")


def test_one_channel_mixed_dumps_its_channel_from_dump_chan_zero():
    _vm, result = _run(dict(analog_samples={"B": [0x33]}), channels=("B",), trigger="L0")
    assert result.analog.channels == ["B"]
    assert set(result.analog["B"].samples) == {0x33}
    assert result.analog.plan.mode.trace_mode is TraceMode.Mixed


def test_a_triggered_mixed_capture_places_both_trigger_indices():
    """Analog lags logic by 3 logic samples (measured 2026-12-20)."""
    from bitscope.capture import MIXED_ANALOG_LAG_SAMPLES

    assert MIXED_ANALOG_LAG_SAMPLES == 3
    _vm, result = _run(trigger="L0", trigger_position=0.5)
    plan = result.logic.plan
    assert result.logic.trigger_index == plan.trigger_sample
    expected = math.floor((plan.trigger_sample + 3) / 2 + 0.5)
    assert result.analog["A"].trigger_index == expected
    assert result.analog["B"].trigger_index == expected
    assert result.logic.sample_rate_sa_per_s == pytest.approx(CLOCK_HZ / 24)
    assert result.analog["A"].sample_rate_sa_per_s == pytest.approx(CLOCK_HZ / 48)


def test_an_untriggered_mixed_shot_capture_is_uniform_at_the_pre_trigger_rate():
    _vm, result = _run(
        dict(cause=TraceStatus.Auto),
        trigger="L0",
        period_s=4000 * 4 / 40e6,
        nsamples=4000,
    )
    assert result.logic.plan.mode.trace_mode is TraceMode.MixedShotChop
    assert result.logic.trigger_index is None
    assert result.logic.rate_switch_index is None
    assert result.logic.sample_rate_sa_per_s == pytest.approx(CLOCK_HZ / 8)
    assert result.analog["A"].sample_rate_sa_per_s == pytest.approx(CLOCK_HZ / 16)
    assert result.analog["A"].trigger_index is None


def test_a_triggered_mixed_shot_capture_reports_both_rate_switches():
    _vm, result = _run(trigger="L0", period_s=4000 * 4 / 40e6, nsamples=4000)
    plan = result.logic.plan
    assert result.logic.rate_switch_index == plan.trace_intro
    assert result.logic.pre_trigger_sample_rate_sa_per_s == pytest.approx(CLOCK_HZ / 8)
    assert result.logic.sample_rate_sa_per_s == pytest.approx(CLOCK_HZ / 4)
    expected = math.floor((plan.trace_intro + 3) / 2 + 0.5)
    assert result.analog["A"].rate_switch_index == expected
    assert result.analog["A"].pre_trigger_sample_rate_sa_per_s == pytest.approx(CLOCK_HZ / 16)


def test_free_run_reports_no_trigger_even_if_the_device_says_done():
    _vm, result = _run()
    assert result.logic.trigger_index is None
    assert result.analog["A"].trigger_index is None


# -- warm-up (C-13) -----------------------------------------------------------


def test_two_channel_entry_runs_a_warm_up_with_a_two_sample_dump():
    """The first two-channel mixed capture after another mode is often swapped.

    Measured: the dump settles it, not the capture --- with no dump 20 of 20
    swapped, with any dump none. Dumping the whole record took about 150 ms,
    enough to miss a one-shot event, so the warm-up dumps two samples. The
    script holds exactly that exchange.
    """
    _vm, result = _run(
        dict(
            analog_samples=[{"A": [0x01], "B": [0x02]}, {"A": [0x10], "B": [0x20]}],
            logic_samples=[[0x00], [0x55]],
        ),
        trigger="A",
    )
    assert set(result.analog["A"].samples) == {0x10}
    assert set(result.logic.samples) == {0x55}


def test_the_warm_up_free_runs_so_it_cannot_consume_the_trigger():
    """A warm-up armed with the caller's trigger consumed a one-shot event.

    Found on the bench: it caught the Uno's one burst, and the capture that
    counted then timed out waiting. The warm-up only has to settle the
    channel phase, which any capture in the mode does, so it compares nothing
    and ends on a short timeout.
    """
    from bitscope.capture import _mixed_warm_up_registers

    plan, registers, _kind = _setup(trigger="L4", trigger_falling=True)
    warm = _mixed_warm_up_registers(MODEL, plan, registers)
    assert warm["TriggerMask"] == 0xFF
    assert warm["KitchenSinkA"] == 0
    for same in ("TraceMode", "BufferMode", "ClockTicks", "ClockScale", "AnalogEnable"):
        assert warm[same] == registers[same], same
    tail_s = plan.nsamples * plan.clock_ticks * plan.clock_scale / CLOCK_HZ
    assert warm["Timeout"] * 256 / CLOCK_HZ <= tail_s + 0.01
    assert list(warm) == list(registers)  # staged in the same order


def test_consecutive_two_channel_mixed_captures_skip_the_warm_up():
    from bitscope.capture import MIXED_TWO_CHANNEL_STATE, capture_mixed
    from tests.conftest import script_mixed_capture, vm_from_script

    request = dict(SLOW, trigger="A", timeout_s=0.1)
    script = script_mixed_capture(
        analog_samples={"A": [0x10], "B": [0x20]}, logic_samples=[0x55], **request
    )
    vm, link = vm_from_script(script)
    vm.last_analog_channels = MIXED_TWO_CHANNEL_STATE
    capture_mixed(vm, **request)
    assert link.exhausted


def test_one_channel_mixed_takes_no_warm_up():
    _vm, _result = _run(dict(analog_samples={"A": [0x10]}), channels=("A",), trigger="A")


def test_a_dual_analog_capture_after_mixed_takes_its_warm_up():
    vm, _result = _run(trigger="A")
    assert vm.last_analog_channels != 2  # capture() warms up unless it is 2
    vm, _result = _run(dict(analog_samples={"A": [0x10]}), channels=("A",), trigger="A")
    assert vm.last_analog_channels != 2


def test_an_interrupted_mixed_capture_still_clears_the_warm_up_state():
    from bitscope.capture import MIXED_TWO_CHANNEL_STATE, capture_mixed
    from tests.conftest import vm_from_script

    vm, _link = vm_from_script([(b"?", [b"?\rBS001003\r"])])
    vm.last_analog_channels = MIXED_TWO_CHANNEL_STATE
    with pytest.raises(Exception, match="unscripted"):
        capture_mixed(vm, **SLOW, trigger="A")
    assert vm.last_analog_channels is None


# -- Scope.capture_mixed ------------------------------------------------------


class _SentError(Exception):
    """Raised by the spy once it has the low-level arguments."""


def _low_level_arguments(monkeypatch, method, **kwargs):
    """Return the keyword arguments ``Scope.<method>`` hands the capture layer."""
    import bitscope.scope as scope_module
    from bitscope.scope import Scope
    from tests.conftest import vm_from_script

    target = {"capture_mixed": "capture_mixed", "capture": "capture"}[method]
    seen = {}

    def spy(vm, **sent):
        seen.update(sent)
        raise _SentError

    monkeypatch.setattr(scope_module, target, spy)
    vm, _link = vm_from_script([(b"?", [b"?\rBS001003\r"])])
    with pytest.raises(_SentError):
        getattr(Scope(vm=vm), method)(**kwargs)
    monkeypatch.undo()
    return seen


def _mixed_trace(monkeypatch, script_kwargs=None, **kwargs):
    """Run Scope.capture_mixed end to end over a fake link."""
    from bitscope.scope import Scope
    from tests.conftest import script_mixed_capture, vm_from_script

    sent = _low_level_arguments(monkeypatch, "capture_mixed", **kwargs)
    script_kwargs = dict(script_kwargs or {})
    script_kwargs.setdefault("analog_samples", {"A": [0x10], "B": [0x20]})
    script_kwargs.setdefault("logic_samples", [0x55])
    if len(sent["channels"]) == 2:
        script_kwargs.setdefault("captures", 2)
    vm, link = vm_from_script(script_mixed_capture(**script_kwargs, **sent))
    trace = Scope(vm=vm).capture_mixed(**kwargs)
    assert link.exhausted
    return trace


SCOPE_SLOW = dict(duration_s=4000 * 24 / 40e6, samples=4000)


def test_mixed_trace_parts_are_the_existing_types(monkeypatch):
    from bitscope.scope import LogicTrace, MixedTrace, Trace, TraceSet

    trace = _mixed_trace(monkeypatch, trigger="A", **SCOPE_SLOW)
    assert isinstance(trace, MixedTrace)
    assert isinstance(trace.analog, TraceSet)
    assert isinstance(trace.analog["A"], Trace)
    assert isinstance(trace.logic, LogicTrace)
    assert trace.cause is TraceStatus.Done


def test_samples_counts_logic_samples_like_capture(monkeypatch):
    """As Scope.capture with two channels: each analog channel gets half."""
    trace = _mixed_trace(monkeypatch, trigger="L0", **SCOPE_SLOW)
    assert len(trace.logic) == 4000
    assert len(trace.analog["A"]) == len(trace.analog["B"]) == 2000


@pytest.mark.parametrize("level", [None, 1.0])
def test_the_window_and_trigger_level_match_capture(monkeypatch, level):
    request = dict(channels=("A", "B"), volts=(-1.0, 3.0), trigger="B", trigger_level_v=level)
    mixed = _low_level_arguments(monkeypatch, "capture_mixed", **request, **SCOPE_SLOW)
    analog = _low_level_arguments(monkeypatch, "capture", **request, **SCOPE_SLOW)
    for key in ("converter_lo", "converter_hi", "trigger_level"):
        assert mixed[key] == analog[key], key


def test_a_logic_trigger_sends_no_analog_level_dependency(monkeypatch):
    sent = _low_level_arguments(monkeypatch, "capture_mixed", trigger="L3", **SCOPE_SLOW)
    assert sent["trigger"] == "L3"
    assert sent["trigger_idle_s"] is None


def test_mixed_volts_use_the_channel_corrections(monkeypatch):
    from bitscope.scope import Scope
    from tests.conftest import vm_from_script

    sent = _low_level_arguments(monkeypatch, "capture_mixed", trigger="A", **SCOPE_SLOW)
    trace = _mixed_trace(monkeypatch, trigger="A", **SCOPE_SLOW)
    scope = Scope(vm=vm_from_script([(b"?", [b"?\rBS001003\r"])])[0])
    for name, count in (("A", 0x10), ("B", 0x20)):
        expected = scope.correction(name).apply(
            scope.calibration.counts_to_volts(
                np.array([count]), sent["converter_lo"], sent["converter_hi"], full_scale=255
            )
        )[0]
        assert trace.analog[name].volts[0] == pytest.approx(expected)


def test_mixed_axes_share_t0_at_the_trigger(monkeypatch):
    trace = _mixed_trace(monkeypatch, trigger="L0", trigger_position=0.5, **SCOPE_SLOW)
    logic = trace.logic
    rate = logic.sample_rate_hz
    assert logic.seconds[logic.trigger_index] == 0.0
    j = np.arange(len(trace.analog["A"]))
    expected = (j * 2 - 3 - logic.trigger_index) / rate
    assert np.allclose(trace.analog["A"].seconds, expected, rtol=0, atol=1e-15)


def test_an_untriggered_mixed_capture_puts_analog_three_logic_samples_early(monkeypatch):
    trace = _mixed_trace(monkeypatch, dict(cause=TraceStatus.Auto), trigger="L0", **SCOPE_SLOW)
    rate = trace.logic.sample_rate_hz
    assert trace.logic.seconds[0] == 0.0
    assert trace.analog["A"].seconds[0] == pytest.approx(-3 / rate)
    assert trace.analog["A"].trigger_index is None


def test_a_mixed_shot_analog_axis_follows_the_logic_rate_switch(monkeypatch):
    trace = _mixed_trace(monkeypatch, trigger="L0", duration_s=4000 * 4 / 40e6, samples=4000)
    logic = trace.logic
    pre, post = logic.pre_trigger_sample_rate_hz, logic.sample_rate_hz
    origin, switch = logic.trigger_index, logic.rate_switch_index
    for j in (10, len(trace.analog["A"]) - 10):
        p = j * 2 - 3
        t = (min(p, switch) - origin) / pre + max(p - switch, 0) / post
        assert trace.analog["A"].seconds[j] == pytest.approx(t, abs=1e-15)
    a = trace.analog["A"]
    assert a.rate_switch_index == math.floor((switch + 3) / 2 + 0.5)
    _volts, rate = a.uniform_span()
    assert rate == pytest.approx(a.sample_rate_hz)  # the post-switch side is longer


def test_the_logic_part_decodes_uart(monkeypatch):
    from bitscope import decode_uart, frames_to_bytes
    from tests.uart_signals import uart_trace

    rate = 40e6 / 24
    burst, _ = uart_trace(b"Hi!", baud=115200, rate_hz=rate, gap_s=0.0)
    samples = list(burst.samples[:4000]) + [0x10] * max(0, 4000 - len(burst.samples))
    trace = _mixed_trace(
        monkeypatch,
        dict(logic_samples=samples),
        trigger="L4",
        trigger_falling=True,
        **SCOPE_SLOW,
    )
    assert frames_to_bytes(decode_uart(trace.logic, "L4", 115200)) == b"Hi!"


def test_scope_capture_mixed_names_a_missing_channel(monkeypatch):
    from bitscope.scope import Scope
    from tests.conftest import vm_from_script

    scope = Scope(vm=vm_from_script([(b"?", [b"?\rBS001003\r"])])[0])
    with pytest.raises(KeyError, match="'C'"):
        scope.capture_mixed(channels=("C",))
    with pytest.raises(ValueError):
        scope.capture_mixed(channels=())


# -- L6 and L7 under an analog trigger -----------------------------------------


def test_an_analog_trigger_makes_l6_and_l7_unavailable(monkeypatch):
    """With an analog trigger, logic bits 6 and 7 are the comparators, not pins.

    Measured 2026-12-20: L6, tied high, toggled with CHB's UART line, and L7
    with CHA's square.
    """
    trace = _mixed_trace(monkeypatch, trigger="B", **SCOPE_SLOW)
    assert trace.logic.unavailable_pins == ("L6", "L7")
    with pytest.raises(ValueError, match="comparator"):
        trace.logic.pin("L6")
    with pytest.raises(ValueError, match="comparator"):
        trace.logic.pin("l7")
    assert trace.logic.pin("L5") is not None


@pytest.mark.parametrize("trigger", ["L0", None])
def test_logic_triggers_and_free_run_keep_l6_and_l7(monkeypatch, trigger):
    trace = _mixed_trace(monkeypatch, trigger=trigger, **SCOPE_SLOW)
    assert trace.logic.unavailable_pins == ()
    trace.logic.pin("L6")


def test_vcd_leaves_out_pins_that_were_not_captured(monkeypatch):
    from bitscope.vcd import to_vcd
    from tests.vcd_reader import read_vcd

    trace = _mixed_trace(monkeypatch, trigger="A", **SCOPE_SLOW)
    vcd = read_vcd(to_vcd(trace.logic, date="fixed"))
    assert vcd.names == ["L0", "L1", "L2", "L3", "L4", "L5"]
    with pytest.raises(ValueError, match="comparator"):
        to_vcd(trace.logic, pins=["L6"], date="fixed")


# -- final-review fixes ---------------------------------------------------------


def test_a_slow_two_channel_capture_can_enter_with_no_timeout():
    """The warm-up must not inherit the caller's timebase.

    It did, so its own short timeout overflowed the counter for any window
    past about 0.56 s, even with timeout_s=None (final review).
    """
    from bitscope.capture import _mixed_warm_up_registers

    plan, registers, _kind = _setup(trigger="A", period_s=5.0, nsamples=4000, timeout_s=None)
    assert plan.clock_scale > 1
    warm = _mixed_warm_up_registers(MODEL, plan, registers)
    assert warm["TraceMode"] == registers["TraceMode"]
    assert warm["ClockScale"] == 1
    assert warm["TraceIntro"] + warm["TraceOutro"] <= 64
    assert 0 < warm["Timeout"] <= 0xFFFF


def test_an_analog_trigger_index_never_points_past_the_end():
    _vm, result = _run(trigger="L0", trigger_position=1.0)
    for name in ("A", "B"):
        analog = result.analog[name]
        assert analog.trigger_index < len(analog.samples)


def test_the_warm_up_does_not_inherit_a_long_idle_filter():
    """The warm-up's edge filter is short whatever the caller's idle is.

    A long trigger_idle_s copied into it stretched the warm-up to ~130 ms,
    enough to arm the real capture after a one-shot event (C-47 again).
    """
    from bitscope.capture import _mixed_warm_up_registers

    plan, registers, _kind = _setup(trigger="L4", trigger_idle_s=0.05)
    assert registers["TriggerIntro"] > 1000
    warm = _mixed_warm_up_registers(MODEL, plan, registers)
    assert (warm["TriggerIntro"], warm["TriggerOutro"]) == (2, 2)
    assert warm["Timeout"] * 256 / CLOCK_HZ < 0.002
