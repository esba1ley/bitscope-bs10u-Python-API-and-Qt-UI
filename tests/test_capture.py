"""Capture planning and sample decoding.

The arithmetic is separated from the device deliberately, so the parts where
subtle errors live are testable with no instrument attached.
"""

from __future__ import annotations

import importlib
from types import SimpleNamespace

import pytest

from bitscope.capture import (
    CAPTURE_MODES,
    BufferMode,
    Capture,
    CaptureSet,
    ConfigurationError,
    KitchenSinkA,
    KitchenSinkB,
    SpockOption,
    TraceMode,
    TraceStatus,
    capture,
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


def test_the_trigger_sample_is_the_edge_not_the_start_of_the_record():
    """``trace_intro`` is not the trigger point, and reporting it as one was a bug.

    The record tiles as intro / edge filter / outro filter / outro, so the edge
    that caused the trigger sits at ``trace_intro + trigger_intro``.
    :func:`plan_capture` shortens ``trace_intro`` by exactly ``trigger_intro``
    so that the edge lands where the caller asked --- which means ``trace_intro``
    alone is early by the filter length, every time. See JOURNAL C-24.
    """
    plan = plan_capture(MODEL, period_s=1e-3, nsamples=1000, trigger_position=0.25)
    assert plan.trigger_intro > 0, "no edge filter here would make this prove nothing"
    assert plan.trigger_sample == plan.trace_intro + plan.trigger_intro


@pytest.mark.parametrize("position", [0.1, 0.25, 0.5, 0.75])
def test_the_trigger_sample_lands_within_a_sample_of_the_asked_position(position):
    """Tight deliberately: a tolerance of +/- trigger_intro is what hid the bug."""
    plan = plan_capture(MODEL, period_s=1e-3, nsamples=1000, trigger_position=position)
    assert plan.trigger_sample == pytest.approx(plan.nsamples * position, abs=1)


def test_a_capture_says_whether_it_was_sampled_uniformly():
    plan = plan_capture(MODEL, period_s=4e-3, nsamples=4000)
    uniform = Capture(samples=[0], cause=TraceStatus.Done, plan=plan, sample_width=2)
    split = Capture(
        samples=[0],
        cause=TraceStatus.Done,
        plan=plan,
        sample_width=2,
        pre_trigger_sample_rate_sa_per_s=5_000_338.0,
    )
    assert uniform.uniformly_sampled is True
    assert split.uniformly_sampled is False


def test_shot_modes_declare_a_different_pre_trigger_clock():
    """Shot modes fill the pre-trigger buffer at a fixed rate, not the asked one.

    Measured on the bench: the pre-trigger rate is 40,002,700 / 8 for every
    AnalogShot tick value from 2 to 5, while the post-trigger rate is the one
    requested. The circular pre-trigger buffer runs at the fastest rate the
    device can sustain and the post-trigger burst runs fast --- which is what
    "shot" means. See ARCHITECTURE, "Shot modes sample the pre-trigger region
    at a fixed rate", and JOURNAL C-30.
    """
    shot = [
        m
        for m in CAPTURE_MODES
        if m.trace_mode in (TraceMode.AnalogShot, TraceMode.AnalogShotChop)
    ]
    assert shot, "no shot modes in the table; this test proves nothing"
    assert all(m.pre_trigger_clock_ticks == 8 for m in shot)
    # LogicShot's pre-trigger region runs at primary_clock / 4 (2026-12-18).
    logic_shot = [m for m in CAPTURE_MODES if m.trace_mode is TraceMode.LogicShot]
    assert [m.pre_trigger_clock_ticks for m in logic_shot] == [4]
    # Mixed shot modes: primary_clock / 8, as AnalogShot (2026-12-20).
    mixed_shot = [
        m
        for m in CAPTURE_MODES
        if m.trace_mode in (TraceMode.MixedShot, TraceMode.MixedShotChop)
    ]
    assert [m.pre_trigger_clock_ticks for m in mixed_shot] == [8, 8]
    rest = [m for m in CAPTURE_MODES if m not in shot + logic_shot + mixed_shot]
    assert all(m.pre_trigger_clock_ticks is None for m in rest)


def test_a_uniform_mode_has_no_separate_pre_trigger_period():
    plan = plan_capture(MODEL, period_s=4e-3, nsamples=4000)
    assert plan.mode.trace_mode is TraceMode.Macro
    assert plan.pre_trigger_sample_period_s(40e6) is None


def test_the_pre_trigger_period_follows_the_fixed_clock_not_the_requested_one():
    plan = plan_capture(MODEL, period_s=0.5e-3, nsamples=4000)
    assert plan.mode.trace_mode is TraceMode.AnalogShot
    assert plan.sample_period_s(40e6) == pytest.approx(5 / 40e6)
    assert plan.pre_trigger_sample_period_s(40e6) == pytest.approx(8 / 40e6)


def test_a_level_trigger_has_no_edge_filter_to_account_for():
    plan = plan_capture(MODEL, period_s=1e-3, nsamples=1000, edge_triggered=False)
    assert plan.trigger_intro == 0
    assert plan.trigger_sample == plan.trace_intro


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


#: Mixed modes and their measured tick bounds (ARCHITECTURE, "Mixed capture,
#: measured"): (analog channels, ticks, expected mode).
MIXED_BOUNDS = [
    (1, 15, TraceMode.Mixed),
    (1, 40, TraceMode.Mixed),
    (1, 8, TraceMode.MixedFast),
    (1, 14, TraceMode.MixedFast),
    (1, 2, TraceMode.MixedShot),
    (1, 5, TraceMode.MixedShot),
    (2, 15, TraceMode.MixedChop),
    (2, 40, TraceMode.MixedChop),
    (2, 8, TraceMode.MixedFastChop),
    (2, 14, TraceMode.MixedFastChop),
    (2, 4, TraceMode.MixedShotChop),
    (2, 5, TraceMode.MixedShotChop),
]


@pytest.mark.parametrize(("analog", "ticks", "mode"), MIXED_BOUNDS)
def test_mixed_modes_are_planned_at_their_measured_tick_bounds(analog, ticks, mode):
    n = 2000
    plan = plan_capture(
        MODEL, period_s=n * ticks / 40e6, nsamples=n, analog_channels=analog, logic=True
    )
    assert (plan.mode.trace_mode, plan.clock_ticks, plan.clock_scale) == (mode, ticks, 1)


def test_mixed_shot_chop_is_not_planned_below_four_ticks():
    """Measured down to 4 ticks; MixedShot alone goes to 2."""
    with pytest.raises(ConfigurationError):
        plan_capture(
            MODEL, period_s=2000 * 3 / 40e6, nsamples=2000, analog_channels=2, logic=True
        )


def test_slow_mixed_plans_use_the_prescaler():
    plan = plan_capture(MODEL, period_s=0.1, nsamples=1000, analog_channels=2, logic=True)
    assert plan.mode.trace_mode == TraceMode.MixedChop
    assert plan.clock_scale > 1
    assert plan.clock_ticks * plan.clock_scale * 1000 == pytest.approx(0.1 * 40e6, rel=0.01)


@pytest.mark.parametrize("analog", [1, 2])
def test_a_mixed_plan_fits_its_6144_sample_slot(analog):
    """Each slot is a 6144-sample ring, not the 12288-byte buffer."""
    plan = plan_capture(
        MODEL, period_s=6144 * 40 / 40e6, nsamples=6144, analog_channels=analog, logic=True
    )
    assert plan.nsamples == 6144
    with pytest.raises(ConfigurationError):
        plan_capture(
            MODEL, period_s=6200 * 40 / 40e6, nsamples=6200, analog_channels=analog, logic=True
        )


def test_mixed_shot_modes_sample_their_pre_trigger_region_at_eight_ticks():
    for analog in (1, 2):
        plan = plan_capture(
            MODEL, period_s=2000 * 4 / 40e6, nsamples=2000, analog_channels=analog, logic=True
        )
        assert plan.mode.pre_trigger_clock_ticks == 8


def test_a_mixed_plan_places_its_edge_by_the_logic_rule():
    """Measured for both trigger kinds: the edge is trigger_outro before TraceIntro."""
    plan = plan_capture(
        MODEL,
        period_s=4000 / 1e6,
        nsamples=4000,
        analog_channels=2,
        logic=True,
        trigger_position=0.5,
    )
    assert plan.trigger_sample == plan.trace_intro - plan.trigger_outro
    assert plan.trigger_sample == 2000
    assert plan.rate_switch_sample == plan.trace_intro


def test_mixed_plans_have_even_sample_counts():
    plan = plan_capture(MODEL, period_s=1001e-6, nsamples=1001, analog_channels=2, logic=True)
    assert plan.nsamples % 2 == 0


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


class TestDualChannelWarmUp:
    """Entering dual-channel mode discards one capture; see capture()'s notes."""

    # The module must be reached through importlib: ``bitscope.capture`` as an
    # attribute resolves to the re-exported *function* of that name, not to the
    # submodule, so a string monkeypatch target would patch the wrong object.
    MODULE = importlib.import_module("bitscope.capture")

    @staticmethod
    def _counting_vm(monkeypatch):
        """Return a stand-in VM and a list of each capture, warm-ups marked."""
        calls = []

        def fake_once(vm, channels=("A",), **kwargs):
            calls.append(tuple(c.upper() for c in channels))
            return CaptureSet(traces={}, cause=TraceStatus.Done, plan=None)

        def fake_warm_up(vm, **kwargs):
            calls.append("warm-up")

        monkeypatch.setattr(TestDualChannelWarmUp.MODULE, "_capture_once", fake_once)
        monkeypatch.setattr(TestDualChannelWarmUp.MODULE, "_dual_warm_up", fake_warm_up)
        return SimpleNamespace(last_analog_channels=None, model=lambda: MODEL), calls

    def test_a_single_channel_capture_is_taken_once(self, monkeypatch):
        vm, calls = self._counting_vm(monkeypatch)
        capture(vm, channels=("A",))
        assert calls == [("A",)]

    def test_entering_dual_channel_mode_runs_one_warm_up(self, monkeypatch):
        vm, calls = self._counting_vm(monkeypatch)
        capture(vm, channels=("A", "B"))
        assert calls == ["warm-up", ("A", "B")], (
            "the first dual capture after single-channel use lands on the wrong "
            "channel order about half the time in MacroChop and must be settled"
        )

    def test_a_run_of_dual_captures_pays_the_cost_only_once(self, monkeypatch):
        vm, calls = self._counting_vm(monkeypatch)
        for _ in range(4):
            capture(vm, channels=("A", "B"))
        assert calls == ["warm-up"] + [("A", "B")] * 4

    def test_returning_to_dual_after_a_single_warms_up_again(self, monkeypatch):
        vm, calls = self._counting_vm(monkeypatch)
        capture(vm, channels=("A", "B"))
        capture(vm, channels=("B",))
        capture(vm, channels=("A", "B"))
        assert calls == ["warm-up", ("A", "B"), ("B",), "warm-up", ("A", "B")]

    def test_the_reverse_transition_costs_nothing(self, monkeypatch):
        """Dual to single is unaffected on hardware, so it must not warm up."""
        vm, calls = self._counting_vm(monkeypatch)
        capture(vm, channels=("A", "B"))
        calls.clear()
        capture(vm, channels=("A",))
        assert calls == [("A",)]

    def test_bad_channels_are_refused_before_any_warm_up(self, monkeypatch):
        vm, calls = self._counting_vm(monkeypatch)
        for bad in (("A", "A"), ("A", "C")):
            with pytest.raises(ValueError):
                capture(vm, channels=bad)
        assert calls == []

    def test_the_wrapper_and_the_implementation_agree_on_their_signature(self):
        """The wrapper restates the parameter list, so it can drift from it.

        Restating beats ``**kwargs``, which would hide the real arguments from
        introspection and editor completion -- but only while the two stay in
        step.
        """
        import inspect

        wrapper = inspect.signature(self.MODULE.capture).parameters
        impl = inspect.signature(self.MODULE._capture_once).parameters
        assert list(wrapper) == list(impl)
        assert [p.default for p in wrapper.values()] == [p.default for p in impl.values()]
        assert [p.annotation for p in wrapper.values()] == [p.annotation for p in impl.values()]


def test_the_dual_warm_up_free_runs_a_short_record():
    """The dual warm-up is short, free-running, and dumps two samples.

    A warm-up armed with the caller's trigger can consume a one-shot event
    (C-47), and at the caller's timebase costs a slow capture's whole length.
    Measured 2026-12-20 (``spike/probe_dual_warm_up.py``): in MacroChop a short
    free-running capture alone left 15 of 30 entries swapped; with a 2-sample
    dump, none. ``TraceIntro`` 0 made the short capture take 177 ms against
    20 ms with 32 pre-trigger samples.
    """
    from bitscope.capture import _configure_registers, _warm_up_registers

    plan = plan_capture(MODEL, period_s=2000 * 100 / 40e6, nsamples=2000, analog_channels=2)
    assert plan.mode.trace_mode is TraceMode.MacroChop
    registers = _configure_registers(
        MODEL,
        plan,
        requested=["A", "B"],
        trigger_channel="A",
        trigger_level=0.5,
        trigger_falling=False,
        timeout_s=None,
        converter_lo=None,
        converter_hi=None,
        awg_running=False,
        analog_filter=True,
    )
    warm = _warm_up_registers(MODEL, plan, registers)
    assert list(warm) == list(registers)
    assert (warm["TriggerMask"], warm["KitchenSinkA"], warm["SpockOption"]) == (0xFF, 0, 0)
    assert (warm["TraceIntro"], warm["TraceOutro"], warm["ClockScale"]) == (32, 32, 1)
    for same in ("TraceMode", "BufferMode", "ClockTicks", "AnalogEnable"):
        assert warm[same] == registers[same], same
    assert 0 < warm["Timeout"] * 256 / 40e6 < 0.01


def test_a_dual_entry_over_the_link_runs_the_warm_up_then_the_capture():
    """End to end: the warm-up's capture and 2-sample dump, then the capture."""
    from tests.conftest import script_capture, vm_from_script

    request = dict(channels=("A", "B"), period_s=2000 * 100 / 40e6, nsamples=2000)
    vm, link = vm_from_script(script_capture(samples=[100], warm_up=True, **request))
    result = capture(vm, **request)
    assert link.exhausted
    assert result.plan.mode.trace_mode is TraceMode.MacroChop
    assert vm.last_analog_channels == 2


def test_a_slow_dual_capture_warms_up_free_running_and_unprescaled():
    """The old warm-up repeated the caller's slow, triggered capture.

    With timeout_s=None it would have waited for the caller's trigger; now a
    5 s request warms up with a short unprescaled capture that ends on its own.
    """
    from tests.conftest import script_capture, vm_from_script

    request = dict(channels=("A", "B"), period_s=5.0, nsamples=2000, timeout_s=None)
    vm, link = vm_from_script(script_capture(samples=[100], warm_up=True, **request))
    capture(vm, **request)
    assert link.exhausted


def test_an_untriggered_shot_capture_is_uniform_at_the_pre_trigger_rate():
    """A shot-mode capture that times out never leaves its pre-trigger clock.

    Measured 2026-12-18: AnalogShot at 8, 10 and 20 MSa/s, ending ``Auto``,
    was uniformly sampled at ``primary_clock / 8`` across the whole record.
    Reporting the requested rate made the time axis and every frequency
    estimate 1.6--4x wrong. See ARCHITECTURE, "Logic capture, measured", and
    JOURNAL C-46.
    """
    from tests.conftest import script_capture, vm_from_script

    model = identify("BS001003")
    request = dict(period_s=0.4e-3, nsamples=4000, timeout_s=0.05)
    plan = plan_capture(model, period_s=request["period_s"], nsamples=request["nsamples"])
    assert plan.mode.trace_mode is TraceMode.AnalogShot  # 10 MSa/s, ticks 4

    vm, link = vm_from_script(
        script_capture(samples=[128], model=model, cause=TraceStatus.Auto, **request)
    )
    result = capture(vm, **request)["A"]
    assert link.exhausted

    clock_hz = model.get("primary_clock_rate_hz")
    assert result.cause is TraceStatus.Auto
    assert result.uniformly_sampled
    assert result.pre_trigger_sample_rate_sa_per_s is None
    assert result.sample_rate_sa_per_s == pytest.approx(clock_hz / 8, rel=1e-12)


# -- logic planning ---------------------------------------------------------
#
# Tick limits are the ones measured on 2026-12-18 (ARCHITECTURE, "Logic
# capture, measured"); they agree with the vendor's clock table.

LOGIC_N = 4000


def _logic_period(ticks: float) -> float:
    return LOGIC_N * ticks / MODEL.get("primary_clock_rate_hz")


@pytest.mark.parametrize(
    ("ticks", "mode"),
    [
        (16384, TraceMode.Logic),
        (5, TraceMode.Logic),
        (4, TraceMode.LogicFast),
        (3, TraceMode.LogicShot),
        (1, TraceMode.LogicShot),
    ],
)
def test_a_logic_plan_picks_each_mode_at_its_tick_limits(ticks, mode):
    plan = plan_capture(
        MODEL, period_s=_logic_period(ticks), nsamples=LOGIC_N, analog_channels=0, logic=True
    )
    assert plan.mode.trace_mode is mode
    assert plan.clock_ticks == ticks
    assert plan.clock_scale == 1
    assert plan.mode.sample_width == 1


def test_logic_shot_samples_its_pre_trigger_region_at_four_ticks():
    clock_hz = MODEL.get("primary_clock_rate_hz")
    plan = plan_capture(
        MODEL, period_s=_logic_period(2), nsamples=LOGIC_N, analog_channels=0, logic=True
    )
    assert plan.mode.trace_mode is TraceMode.LogicShot
    assert plan.pre_trigger_sample_period_s(clock_hz) == pytest.approx(4 / clock_hz)


def test_logic_just_under_eighty_megasamples_rounds_to_logic_shot_at_forty():
    """The planner picks the nearest rate, keeping the window, not the count.

    79.9 MSa/s is 0.5006 ticks, which rounds to 1: LogicShot at 40 MSa/s, with
    the 50 us window kept and the sample count roughly halved. Not refused.
    """
    clock_hz = MODEL.get("primary_clock_rate_hz")
    period_s = LOGIC_N / 79.9e6
    plan = plan_capture(
        MODEL, period_s=period_s, nsamples=LOGIC_N, analog_channels=0, logic=True
    )
    assert plan.mode.trace_mode is TraceMode.LogicShot
    assert plan.clock_ticks == 1
    assert clock_hz / plan.clock_ticks == pytest.approx(40e6, rel=1e-3)
    assert plan.nsamples == round(period_s * clock_hz)


def test_logic_just_over_eighty_megasamples_is_refused():
    """0.4994 ticks rounds to 0, which no logic mode accepts."""
    with pytest.raises(ConfigurationError):
        plan_capture(
            MODEL, period_s=LOGIC_N / 80.1e6, nsamples=LOGIC_N, analog_channels=0, logic=True
        )


def test_no_analog_channels_without_logic_names_the_empty_request():
    with pytest.raises(ConfigurationError, match="nothing to capture") as refused:
        plan_capture(MODEL, period_s=1e-3, nsamples=1000, analog_channels=0)
    assert "no capture mode fits" not in str(refused.value)


def test_analog_capture_refuses_a_logic_plan(monkeypatch):
    """Analog capture writes comparator and converter registers.

    Sent with a logic trace mode, they would capture garbage while reporting
    success. Until ``capture_logic`` exists, a logic plan must stop here,
    before anything beyond identification reaches the device.
    """
    from tests.conftest import vm_from_script

    logic_plan = plan_capture(
        MODEL, period_s=_logic_period(40), nsamples=LOGIC_N, analog_channels=0, logic=True
    )
    module = importlib.import_module("bitscope.capture")
    monkeypatch.setattr(module, "plan_capture", lambda *_a, **_k: logic_plan)
    vm, link = vm_from_script([(b"?", [b"?\rBS001003\r"])])
    with pytest.raises(ConfigurationError, match="capture_logic"):
        capture(vm, channels=("A",))
    assert link.exhausted


# -- logic trigger placement and the idle qualifier ---------------------------
#
# Measured 2026-12-19 (ARCHITECTURE, "Logic capture, measured"): the edge lands
# at TraceIntro - TriggerOutro samples, and LogicShot changes rate at
# TraceIntro. The reverse of analog.


def _logic_plan(position=0.25, ticks=40, n=1000, **kwargs):
    clock_hz = MODEL.get("primary_clock_rate_hz")
    return plan_capture(
        MODEL,
        period_s=n * ticks / clock_hz,
        nsamples=n,
        analog_channels=0,
        logic=True,
        trigger_position=position,
        **kwargs,
    )


@pytest.mark.parametrize("position", [0.1, 0.25, 0.5])
def test_a_logic_plan_places_its_edge_at_the_trigger_position(position):
    plan = _logic_plan(position)
    assert plan.trigger_sample == round(1000 * position)
    assert plan.trace_intro == plan.trigger_sample + plan.trigger_outro


def test_a_logic_plan_switches_rate_at_trace_intro():
    shot = _logic_plan(ticks=2, n=4000)
    assert shot.mode.trace_mode is TraceMode.LogicShot
    assert shot.rate_switch_sample == shot.trace_intro == shot.trigger_sample + 4
    analog = plan_capture(MODEL, period_s=0.4e-3, nsamples=4000)
    assert analog.rate_switch_sample == analog.trigger_sample


def test_the_idle_qualifier_is_written_in_whole_sample_pairs():
    assert _logic_plan(trigger_idle_s=3e-6).trigger_intro == 4  # the minimum
    assert _logic_plan(trigger_idle_s=51e-6).trigger_intro == 52


def test_the_idle_qualifier_defaults_to_four_samples():
    assert _logic_plan(trigger_idle_s=None).trigger_intro == 4


def test_an_idle_qualifier_beyond_the_register_is_refused_naming_its_limit():
    with pytest.raises(ConfigurationError, match=r"131\.07 ms"):
        _logic_plan(trigger_idle_s=0.2)


def test_an_idle_longer_than_the_pre_trigger_region_still_places_the_edge():
    """Measured: placement held with TraceIntro shorter than the idle period."""
    plan = _logic_plan(0.1, trigger_idle_s=500e-6)
    assert plan.trigger_intro == 500
    assert plan.trigger_sample == 100


@pytest.mark.parametrize("position", [0.0, 1.0])
def test_logic_trigger_positions_at_the_ends_report_where_the_edge_lands(position):
    plan = _logic_plan(position)
    assert 0 <= plan.trigger_sample <= plan.nsamples
    assert plan.trigger_sample == plan.trace_intro - plan.trigger_outro
    assert plan.trace_intro + plan.trace_outro == plan.nsamples


# -- low-level logic capture ----------------------------------------------------


def _logic_registers(**kwargs):
    module = importlib.import_module("bitscope.capture")
    args = dict(period_s=1e-3, nsamples=1000, trigger="L0", trigger_falling=False)
    args.update(kwargs)
    _plan, registers, _ = module._logic_setup(
        MODEL,
        period_s=args.pop("period_s"),
        nsamples=args.pop("nsamples"),
        trigger=args.pop("trigger"),
        trigger_falling=args.pop("trigger_falling"),
        trigger_position=args.pop("trigger_position", 0.25),
        trigger_idle_s=args.pop("trigger_idle_s", None),
        timeout_s=args.pop("timeout_s", 0.1),
        awg_running=args.pop("awg_running", False),
    )
    assert not args
    return registers


def _pattern(trigger, trigger_falling=False):
    return importlib.import_module("bitscope.capture")._trigger_pattern(
        trigger, trigger_falling
    )


def test_a_rising_pin_trigger_compares_only_that_pin():
    assert _pattern("L3") == (0x08, 0xF7)
    assert _pattern("L3", trigger_falling=True) == (0x00, 0xF7)


def test_a_pattern_trigger_compares_each_named_pin():
    assert _pattern({"L0": 1, "L2": 0}) == (0x01, 0xFA)


def test_pin_names_are_case_insensitive():
    assert _pattern("l3") == _pattern("L3")
    assert _pattern({"l0": 1}) == _pattern({"L0": 1})


@pytest.mark.parametrize("name", ["L8", "A", " L3", "L", "3"])
def test_an_unknown_pin_is_a_key_error_naming_the_valid_pins(name):
    with pytest.raises(KeyError, match="L0") as refused:
        _pattern(name)
    assert "L7" in str(refused.value)


def test_a_pattern_level_other_than_zero_or_one_is_refused():
    with pytest.raises(ValueError, match="0 or 1"):
        _pattern({"L0": 2})


def test_an_empty_pattern_is_refused():
    with pytest.raises(ValueError, match="empty"):
        _pattern({})


def test_trigger_falling_with_a_pattern_is_refused():
    with pytest.raises(ValueError, match="trigger_falling"):
        _pattern({"L0": 1}, trigger_falling=True)


def test_logic_registers_disable_the_analog_front_end():
    registers = _logic_registers()
    assert registers["KitchenSinkA"] == 0
    assert registers["AnalogEnable"] == 0
    assert registers["DigitalEnable"] == 0xFF
    assert registers["SpockOption"] == 0
    assert registers["TriggerLogic"] == 0x01
    assert registers["TriggerMask"] == 0xFE
    assert registers["TriggerIntro"] == 2  # 4 samples, in sample pairs
    assert registers["TriggerOutro"] == 2
    assert registers["TraceMode"] == TraceMode.Logic


def test_logic_registers_keep_a_running_generator():
    registers = _logic_registers(awg_running=True)
    assert registers["KitchenSinkB"] & KitchenSinkB.WaveformGeneratorEnable
    assert not _logic_registers()["KitchenSinkB"] & KitchenSinkB.WaveformGeneratorEnable


def test_free_run_registers():
    """Measured 2026-12-19: comparing no pins never fires; it is a timeout capture."""
    registers = _logic_registers(trigger=None, trigger_position=0.5)
    assert registers["TriggerMask"] == 0xFF
    assert registers["Timeout"] > 0
    position_zero = _logic_plan(0.0)
    assert registers["TraceIntro"] == position_zero.trace_intro  # position ignored


def test_free_run_without_a_timeout_is_refused():
    with pytest.raises(ValueError, match="timeout"):
        _logic_registers(trigger=None, timeout_s=None)


def _run_logic(script_kwargs, **kwargs):
    from bitscope.capture import capture_logic
    from tests.conftest import script_logic_capture, vm_from_script

    vm, link = vm_from_script(script_logic_capture(**script_kwargs, **kwargs))
    result = capture_logic(vm, **kwargs)
    assert link.exhausted
    return vm, result


def test_a_logic_capture_dumps_raw_bytes():
    _vm, result = _run_logic(dict(samples=[0x42, 0x43]), trigger="L0", nsamples=1000)
    assert result.sample_width == 1
    assert result.samples[:4] == [0x42, 0x43, 0x42, 0x43]
    assert len(result.samples) == 1000
    assert result.trigger_index == result.plan.trigger_sample


def test_a_timed_out_logic_shot_capture_is_uniform_at_the_pre_trigger_rate():
    clock_hz = MODEL.get("primary_clock_rate_hz")
    _vm, result = _run_logic(
        dict(samples=[0x42], cause=TraceStatus.Auto),
        trigger="L0",
        period_s=4000 / clock_hz,
        nsamples=4000,
    )
    assert result.plan.mode.trace_mode is TraceMode.LogicShot
    assert result.trigger_index is None
    assert result.pre_trigger_sample_rate_sa_per_s is None
    assert result.rate_switch_index is None
    assert result.sample_rate_sa_per_s == pytest.approx(clock_hz / 4, rel=1e-12)


def test_a_triggered_logic_shot_capture_reports_its_rate_switch():
    clock_hz = MODEL.get("primary_clock_rate_hz")
    _vm, result = _run_logic(
        dict(samples=[0x42]), trigger="L0", period_s=2 * 4000 / clock_hz, nsamples=4000
    )
    assert result.plan.mode.trace_mode is TraceMode.LogicShot
    assert result.trigger_index == result.plan.trigger_sample
    assert result.rate_switch_index == result.plan.rate_switch_sample
    assert result.pre_trigger_sample_rate_sa_per_s == pytest.approx(clock_hz / 4, rel=1e-12)
    assert result.sample_rate_sa_per_s == pytest.approx(clock_hz / 2, rel=1e-12)


def test_free_run_reports_no_trigger_index_even_if_the_device_says_done():
    _vm, result = _run_logic(dict(samples=[0x42]), trigger=None)
    assert result.trigger_index is None


def test_a_logic_capture_resets_the_dual_channel_warm_up():
    """C-13: the next dual-channel analog capture must take its warm-up."""
    from bitscope.capture import capture_logic
    from tests.conftest import script_logic_capture, vm_from_script

    vm, _link = vm_from_script(script_logic_capture(samples=[0], trigger="L0"))
    vm.last_analog_channels = 2
    capture_logic(vm, trigger="L0")
    assert vm.last_analog_channels is None


def test_an_analog_shot_capture_reports_its_rate_switch_at_the_edge():
    """Analog shot modes switch rate at the edge (C-30); uniform modes have none."""
    from tests.conftest import script_capture, vm_from_script

    request = dict(period_s=0.4e-3, nsamples=4000)
    vm, _link = vm_from_script(script_capture(samples=[128], model=MODEL, **request))
    result = capture(vm, **request)["A"]
    assert result.rate_switch_index == result.trigger_index
    vm, _link = vm_from_script(script_capture(samples=[128], model=MODEL))
    assert capture(vm)["A"].rate_switch_index is None


def test_an_interrupted_logic_capture_still_resets_the_dual_channel_warm_up():
    """Once the device may be in a logic mode, the warm-up flag must be clear.

    Ctrl-C during a capture that never triggers, or a link error, used to
    leave ``last_analog_channels`` at 2, so the next dual capture skipped its
    warm-up and came back transposed about a quarter of the time (C-13).
    """
    from bitscope.capture import capture_logic
    from tests.conftest import vm_from_script

    vm, _link = vm_from_script([(b"?", [b"?\rBS001003\r"])])  # nothing after identify
    vm.last_analog_channels = 2
    with pytest.raises(Exception, match="unscripted"):
        capture_logic(vm, trigger="L0")
    assert vm.last_analog_channels is None


# -- review minors, 2026-12-19 ------------------------------------------------


def test_a_tail_beyond_the_timeout_counter_names_the_idle_and_no_wait():
    """An idle qualifier lengthens the tail; the error must say so, not blame the position."""
    clock_hz = MODEL.get("primary_clock_rate_hz")
    with pytest.raises(ConfigurationError) as refused:
        _logic_registers(period_s=1000 * 16384 / clock_hz, trigger_idle_s=10.0, timeout_s=0.1)
    message = str(refused.value)
    assert "trigger_idle_s" in message
    assert "timeout_s=None" in message
    assert "-" not in message.split("longest")[-1].split("s.")[0]  # never negative


def test_a_pattern_naming_a_pin_twice_is_refused():
    with pytest.raises(ValueError, match="L3"):
        _pattern({"L3": 1, "l3": 0})


@pytest.mark.parametrize("level", [1.0, "1", None])
def test_a_pattern_level_must_be_the_integer_zero_or_one(level):
    with pytest.raises(ValueError, match="0 or 1"):
        _pattern({"L0": level})


def test_trigger_falling_without_a_trigger_is_refused():
    with pytest.raises(ValueError, match="trigger_falling"):
        _pattern(None, trigger_falling=True)


def test_logic_setup_returns_the_pattern_it_encoded():
    module = importlib.import_module("bitscope.capture")
    _plan, registers, pattern = module._logic_setup(
        MODEL,
        period_s=1e-3,
        nsamples=1000,
        trigger={"L0": 1, "L2": 0},
        trigger_falling=False,
        trigger_position=0.25,
        trigger_idle_s=None,
        timeout_s=0.1,
        awg_running=False,
    )
    assert pattern == (registers["TriggerLogic"], registers["TriggerMask"]) == (0x01, 0xFA)


def test_a_logic_dump_wraps_round_the_buffer():
    """A trace ending near the start of the buffer dumps from its far end."""
    from bitscope.capture import _dump_registers

    plan = _logic_plan()
    registers = _dump_registers(
        plan, address=100, buffer_width=12288, dump_channel=0, per_channel=1000
    )
    assert registers["SampleAddress"] == 12288 - 900
    _vm, result = _run_logic(dict(samples=[0x42], address=100), trigger="L0")
    assert len(result.samples) == 1000


def test_a_logic_capture_records_when_the_trace_completed(monkeypatch):
    """The hold-off is timed from the status reply, not from after the dump."""
    from types import SimpleNamespace

    readings = iter([10.0, 99.0, 99.0, 99.0])
    module = importlib.import_module("bitscope.capture")
    monkeypatch.setattr(module, "time", SimpleNamespace(monotonic=lambda: next(readings)))
    _vm, result = _run_logic(dict(samples=[0x42]), trigger="L0")
    assert result.completed_monotonic_s == 10.0


def test_the_analog_guard_against_a_logic_plan_names_the_logic_call(monkeypatch):
    from tests.conftest import vm_from_script

    module = importlib.import_module("bitscope.capture")
    logic_plan = _logic_plan()
    monkeypatch.setattr(module, "plan_capture", lambda *_a, **_k: logic_plan)
    vm, _link = vm_from_script([(b"?", [b"?\rBS001003\r"])])
    with pytest.raises(ConfigurationError) as refused:
        capture(vm, channels=("A",))
    assert "not built yet" not in str(refused.value)
    assert "capture_logic" in str(refused.value)


def test_an_interrupted_capture_clears_the_dual_channel_state():
    """A capture that dies after its writes leaves the dual state clear.

    After dual captures, an interrupted single-channel capture leaves the
    device in single mode, so the next dual capture must warm up.
    """
    from tests.conftest import vm_from_script

    vm, _link = vm_from_script([(b"?", [b"?\rBS001003\r"])])
    vm.last_analog_channels = 2
    with pytest.raises(Exception, match="unscripted"):
        capture(vm, channels=("A",))
    assert vm.last_analog_channels is None


def test_a_dual_capture_whose_timeout_cannot_fit_sends_nothing():
    """The warm-up has its own timeout, so the caller's is checked first."""
    from tests.conftest import vm_from_script

    vm, link = vm_from_script([(b"?", [b"?\rBS001003\r"])])
    vm.model()
    with pytest.raises(ConfigurationError, match="timeout"):
        capture(vm, channels=("A", "B"), timeout_s=10.0)
    assert link.exhausted
