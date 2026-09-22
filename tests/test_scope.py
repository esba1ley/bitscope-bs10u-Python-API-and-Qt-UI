"""The instrument-level API.

``Trace`` and ``TraceSet`` are pure data and are tested here. ``Scope.capture``
needs a device and is covered in ``test_hardware.py``.
"""

from __future__ import annotations

import numpy as np
import pytest

from bitscope.capture import TraceStatus
from bitscope.scope import NoDeviceError, Scope, Trace, TraceSet, time_axis


def make_trace(
    channel="A",
    volts=None,
    window=(-1.0, 4.5),
    cause=TraceStatus.Done,
    pre_trigger_sample_rate_hz=None,
):
    """Build a Trace without touching hardware."""
    values = np.array([0.0, 1.0, 2.0, 3.0] if volts is None else volts, dtype=float)
    seconds = (np.arange(len(values)) - 1) / 1000.0
    return Trace(
        channel=channel,
        volts=values,
        seconds=seconds,
        counts=np.arange(len(values), dtype=np.int64),
        sample_rate_hz=1000.0,
        trigger_index=1,
        cause=cause,
        window_v=window,
        pre_trigger_sample_rate_hz=pre_trigger_sample_rate_hz,
    )


# -- Trace ----------------------------------------------------------------


def test_length_is_the_sample_count():
    assert len(make_trace()) == 4


def test_summary_statistics():
    trace = make_trace(volts=[-2.0, 0.0, 2.0])
    assert trace.peak_to_peak_v == pytest.approx(4.0)
    assert trace.mean_v == pytest.approx(0.0)
    assert trace.rms_v == pytest.approx(np.sqrt(8 / 3))


def test_rms_is_about_zero_not_about_the_mean():
    """A DC level contributes to RMS, as it must for a voltage measurement."""
    assert make_trace(volts=[2.0, 2.0, 2.0]).rms_v == pytest.approx(2.0)


def test_duration_spans_the_capture():
    assert make_trace().duration_s == pytest.approx(3 / 1000.0)


def test_time_is_zero_at_the_trigger():
    trace = make_trace()
    assert trace.seconds[trace.trigger_index] == pytest.approx(0.0)
    assert trace.seconds[0] < 0  # pre-trigger samples are negative


def test_triggered_reflects_the_cause():
    assert make_trace(cause=TraceStatus.Done).triggered
    assert not make_trace(cause=TraceStatus.Auto).triggered
    assert not make_trace(cause=TraceStatus.Stop).triggered


def test_clipping_is_detected_at_the_window_edges():
    assert make_trace(volts=[-1.0, 0.0, 1.0], window=(-1.0, 4.5)).clipped()
    assert make_trace(volts=[0.0, 1.0, 4.5], window=(-1.0, 4.5)).clipped()
    assert not make_trace(volts=[0.0, 1.0, 2.0], window=(-1.0, 4.5)).clipped()


def test_accuracy_flags_default_to_untraceable():
    """Nothing should silently imply a calibrated measurement."""
    trace = make_trace()
    assert trace.volts_are_absolute is False
    assert trace.seconds_are_absolute is False


# -- TraceSet -------------------------------------------------------------


def test_lookup_is_case_insensitive():
    traces = TraceSet(traces={"A": make_trace("A")})
    assert traces["a"] is traces["A"]


def test_an_uncaptured_channel_explains_itself():
    """A bare KeyError would not tell the caller what to do."""
    traces = TraceSet(traces={"B": make_trace("B")})
    with pytest.raises(KeyError, match=r"was not captured.*\['B'\]"):
        traces["A"]


def test_a_set_reports_its_channels():
    traces = TraceSet(traces={"B": make_trace("B"), "A": make_trace("A")})
    assert traces.channels == ["A", "B"]
    assert len(traces) == 2
    assert sorted(traces) == ["A", "B"]


# -- Scope construction ---------------------------------------------------


def test_no_device_raises_a_helpful_error(monkeypatch):
    monkeypatch.setattr("bitscope.scope.SerialLink.discover", staticmethod(list))
    with pytest.raises(NoDeviceError, match=r"/dev/cu\.usbserial"):
        Scope()


def test_a_virtual_machine_can_be_injected():
    """So the API is testable, and so a caller can configure the link.

    The injected machine still has to behave like a device: the scope asks it
    which model it is before it can pick a calibration.
    """
    from bitscope.transport import FakeLink, Transport
    from bitscope.vm import VirtualMachine

    link = FakeLink([(b"?", [b"?\rBS001003\r"])])
    scope = Scope(vm=VirtualMachine(Transport(link)))
    assert scope.port == "<injected>"
    assert scope.revision == "BS001003"
    assert scope.calibration.is_absolute is True
    assert link.exhausted


def test_an_injected_machine_is_not_reset():
    """Resetting would discard state a caller deliberately configured."""
    from bitscope.transport import FakeLink, Transport
    from bitscope.vm import VirtualMachine

    link = FakeLink([(b"?", [b"?\rBS001003\r"])])
    Scope(vm=VirtualMachine(Transport(link)))
    assert b"!" not in link.writes


def test_the_widest_window_is_the_default_capture_range():
    from bitscope.transport import FakeLink, Transport
    from bitscope.vm import VirtualMachine

    link = FakeLink([(b"?", [b"?\rBS001003\r"])])
    scope = Scope(vm=VirtualMachine(Transport(link)))
    bottom, top = scope.widest_window_v
    cal = scope.calibration
    assert (bottom, top) == cal.window(cal.lo_min, cal.hi_max)
    assert top > bottom


# -- trigger level --------------------------------------------------------


class _CaptureReachedError(Exception):
    """Raised by the spy below to end the call once the level is captured."""


def _spying_scope(monkeypatch):
    """Build a Scope whose capture() records its arguments instead of running."""
    from bitscope.transport import FakeLink, Transport
    from bitscope.vm import VirtualMachine

    link = FakeLink([(b"?", [b"?\rBS001003\r"])])
    scope = Scope(vm=VirtualMachine(Transport(link)))
    seen: dict = {}

    def spy(_vm, **kwargs):
        seen.update(kwargs)
        raise _CaptureReachedError

    monkeypatch.setattr("bitscope.scope.capture", spy)
    return scope, seen


@pytest.mark.parametrize("asked", [0.5, 1.6, 2.2, 3.0])
def test_the_trigger_level_is_referred_to_the_converter_not_the_window(monkeypatch, asked):
    """The comparator takes a fraction of the converter's *full* range.

    It was normalised against the requested capture window instead. Measured on
    the bench with a 0--3.3 V triangle inside a (-1, 4.5) window: asking for
    1.60 V triggered at 1.13 V, asking for 2.20 V triggered at 3.13 V, and any
    level outside roughly 1.27--2.25 V never triggered at all --- the capture
    silently fell back to its timeout. See JOURNAL C-26.
    """
    scope, seen = _spying_scope(monkeypatch)
    with pytest.raises(_CaptureReachedError):
        scope.capture(channels=("A",), volts=(-1.0, 4.5), trigger_level_v=asked)
    assert seen["trigger_level"] == pytest.approx(scope.calibration.volts_to_register(asked))


def test_the_default_trigger_level_sits_mid_window(monkeypatch):
    """Defaulting to the middle of the window is right; converting it is the fix."""
    scope, seen = _spying_scope(monkeypatch)
    with pytest.raises(_CaptureReachedError):
        scope.capture(channels=("A",), volts=(-1.0, 4.5))
    cal = scope.calibration
    assert seen["trigger_level"] == pytest.approx(cal.volts_to_register(1.75))


@pytest.mark.parametrize("asked", [-40.0, 40.0])
def test_an_unreachable_trigger_level_is_clamped_to_the_register_range(monkeypatch, asked):
    """``TriggerLevel`` is ``U0.16``; a value outside [0, 1) cannot be encoded."""
    scope, seen = _spying_scope(monkeypatch)
    with pytest.raises(_CaptureReachedError):
        scope.capture(channels=("A",), volts=(-1.0, 4.5), trigger_level_v=asked)
    assert 0.0 <= seen["trigger_level"] <= 1.0


# -- time axis ------------------------------------------------------------


def test_a_uniform_time_axis_is_evenly_spaced_and_zero_at_the_trigger():
    t = time_axis(8, trigger_index=3, sample_rate_hz=1000.0)
    assert t[3] == 0.0
    assert np.allclose(np.diff(t), 1e-3)


def test_a_shot_mode_time_axis_changes_spacing_at_the_trigger():
    """Pre-trigger samples are not spaced at the reported rate in shot modes.

    Measured on the bench: AnalogShot fills its pre-trigger buffer at a fixed
    40,002,700 / 8 whatever rate is asked for, and bursts at the asked rate
    after. A uniform axis put every pre-trigger sample at the wrong time --- a
    quarter of the record by default. See JOURNAL C-30.
    """
    t = time_axis(8, trigger_index=4, sample_rate_hz=1000.0, pre_trigger_sample_rate_hz=500.0)
    assert t[4] == 0.0
    assert np.allclose(np.diff(t[:5]), 2e-3)  # pre-trigger: 1/500
    assert np.allclose(np.diff(t[4:]), 1e-3)  # post-trigger: 1/1000
    assert t[0] == pytest.approx(-8e-3)  # four samples at 2 ms


def test_a_time_axis_without_a_trigger_starts_at_zero():
    """An untriggered capture has no trigger point to zero on."""
    t = time_axis(4, trigger_index=None, sample_rate_hz=1000.0)
    assert t[0] == 0.0
    assert np.allclose(np.diff(t), 1e-3)


def test_a_uniform_trace_spans_its_whole_record():
    trace = make_trace(volts=[0.0, 1.0, 2.0, 3.0])
    volts, rate = trace.uniform_span()
    assert len(volts) == 4
    assert rate == trace.sample_rate_hz


def test_a_split_trace_spans_only_the_post_trigger_part():
    """Frequency-domain analysis needs uniformly spaced samples.

    The post-trigger portion is uniform on its own, so it is what a spectrum,
    a waterfall or a frequency readout must be computed from.
    """
    trace = make_trace(volts=[0.0, 1.0, 2.0, 3.0], pre_trigger_sample_rate_hz=500.0)
    volts, rate = trace.uniform_span()
    assert list(volts) == [1.0, 2.0, 3.0]  # make_trace puts the trigger at index 1
    assert rate == trace.sample_rate_hz


# -- per-channel correction -------------------------------------------------


def test_a_scope_exposes_a_correction_per_channel():
    from bitscope.transport import FakeLink, Transport
    from bitscope.vm import VirtualMachine

    link = FakeLink([(b"?", [b"?\rBS001003\r"])])
    scope = Scope(vm=VirtualMachine(Transport(link)))
    assert scope.correction("A").gain == pytest.approx(1.00080)
    assert scope.correction("B").gain == pytest.approx(1.0)
    assert scope.correction("a").gain == scope.correction("A").gain


def test_one_uncalibrated_channel_does_not_speak_for_the_other(monkeypatch):
    """The flags are per trace, so a dual capture can return one of each.

    A device-level flag would have let one uncalibrated channel mark the other
    untraceable, or worse, let a calibrated one vouch for it.
    """
    from bitscope.calibrate import ChannelCorrection
    from bitscope.transport import FakeLink, Transport
    from bitscope.vm import VirtualMachine

    link = FakeLink([(b"?", [b"?\rBS001003\r"])])
    scope = Scope(vm=VirtualMachine(Transport(link)))
    scope._corrections["B"] = ChannelCorrection()  # as an unknown model would be
    assert scope.correction("A").is_absolute is True
    assert scope.correction("B").is_absolute is False
    assert scope.volts_are_absolute is False


def test_an_unknown_channel_names_what_exists():
    from bitscope.transport import FakeLink, Transport
    from bitscope.vm import VirtualMachine

    link = FakeLink([(b"?", [b"?\rBS001003\r"])])
    scope = Scope(vm=VirtualMachine(Transport(link)))
    with pytest.raises(KeyError, match="'C'"):
        scope.correction("C")
