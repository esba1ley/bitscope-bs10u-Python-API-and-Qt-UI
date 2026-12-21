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
    monkeypatch.setattr("bitscope.scope.SerialLink.ports", staticmethod(list))
    with pytest.raises(NoDeviceError, match=r"/dev/cu\.usbserial"):
        Scope()


def _bitscope_port(serial):
    from bitscope.transport import PortInfo

    return PortInfo(
        device=f"/dev/cu.usbserial-{serial}",
        serial_number=serial,
        manufacturer="METACHIP",
        product=None,
        description=None,
    )


class _OpenedError(Exception):
    """Raised by the stand-in SerialLink to report which port Scope opened."""

    def __init__(self, port):
        super().__init__(port)
        self.port = port


def _rig(monkeypatch, *serials):
    """Present ``serials`` as attached BitScopes; opening one raises _OpenedError."""

    class StandInLink:
        @staticmethod
        def ports():
            return [_bitscope_port(serial) for serial in serials]

        def __init__(self, port):
            raise _OpenedError(port)

    monkeypatch.setattr("bitscope.scope.SerialLink", StandInLink)


def test_two_bitscopes_and_no_choice_is_refused_rather_than_guessed(monkeypatch):
    from bitscope import AmbiguousDeviceError

    _rig(monkeypatch, "U1", "U2")
    with pytest.raises(AmbiguousDeviceError) as err:
        Scope()
    message = str(err.value)
    assert "/dev/cu.usbserial-U1 (U1)" in message
    assert "/dev/cu.usbserial-U2 (U2)" in message
    # Existing ``except NoDeviceError`` handlers still catch it.
    assert isinstance(err.value, NoDeviceError)


def test_a_serial_selects_its_port(monkeypatch):
    _rig(monkeypatch, "U1", "U2")
    with pytest.raises(_OpenedError) as opened:
        Scope(serial="U2")
    assert opened.value.port == "/dev/cu.usbserial-U2"


def test_a_lone_bitscope_needs_no_choice(monkeypatch):
    _rig(monkeypatch, "U1")
    with pytest.raises(_OpenedError) as opened:
        Scope()
    assert opened.value.port == "/dev/cu.usbserial-U1"


def test_a_missing_serial_names_the_serials_found(monkeypatch):
    _rig(monkeypatch, "U1", "U2")
    with pytest.raises(NoDeviceError, match=r"U9.*U1.*U2"):
        Scope(serial="U9")


def test_a_port_opens_that_unit_even_with_two_attached(monkeypatch):
    _rig(monkeypatch, "U1", "U2")
    with pytest.raises(_OpenedError) as opened:
        Scope("/dev/cu.usbserial-U2")
    assert opened.value.port == "/dev/cu.usbserial-U2"


def test_a_port_without_a_serial_is_named_as_such(monkeypatch):
    from bitscope.transport import PortInfo

    bare = PortInfo("/dev/cu.usbserial-X", None, None, None, None)
    monkeypatch.setattr("bitscope.scope.SerialLink.ports", staticmethod(lambda: [bare]))
    with pytest.raises(NoDeviceError, match="found no serial") as err:
        Scope(serial="U9")
    assert "None" not in str(err.value)


@pytest.mark.parametrize("other", ["port", "vm"])
def test_a_serial_with_a_port_or_machine_is_refused(monkeypatch, other):
    from bitscope.transport import FakeLink, Transport
    from bitscope.vm import VirtualMachine

    _rig(monkeypatch, "U1", "U2")
    if other == "port":
        kwargs = {"port": "/dev/cu.usbserial-U1"}
    else:
        kwargs = {"vm": VirtualMachine(Transport(FakeLink([])))}
    with pytest.raises(ValueError, match=f"serial='U2'.*{other}="):
        Scope(serial="U2", **kwargs)


def test_a_missing_serial_with_nothing_attached_says_so(monkeypatch):
    _rig(monkeypatch)
    with pytest.raises(NoDeviceError, match=r"U9.*no BitScope"):
        Scope(serial="U9")


def test_the_links_serial_reaches_the_scope():
    from bitscope.transport import FakeLink, Transport
    from bitscope.vm import VirtualMachine

    link = FakeLink([(b"?", [b"?\rBS001003\r"])], serial_number="U1")
    scope = Scope(vm=VirtualMachine(Transport(link)))
    assert scope.serial == "U1"
    # No units entry for U1, so the serial is the best name there is.
    assert scope.unit_label == "U1"
    assert repr(scope) == "<Scope BS001003 \u00b7 U1 on <injected>>"


def test_a_scope_with_no_serial_is_unidentified():
    scope = _plain_scope()
    assert scope.serial is None
    assert scope.unit_label == "unidentified"
    assert repr(scope) == "<Scope BS001003 \u00b7 unidentified on <injected>>"


def _units_file(tmp_path, serial, clock_hz=40_004_000):
    path = tmp_path / "units.yaml"
    path.write_text(
        "schema: bitscope-units/1\n"
        "units:\n"
        f"  {serial}:\n"
        "    revision: BS001003\n"
        "    label: unit 9\n"
        "    constants:\n"
        "      primary_clock_rate_hz:\n"
        f"        value: {clock_hz}\n"
        "        provenance: measured\n"
        "        method: a test\n"
        "        date: 2026-11-15\n"
        "        reference: a test reference\n"
        "        uncertainty: 1000\n"
    )
    return path


def test_a_labelled_unit_reports_itself(tmp_path):
    from bitscope.transport import FakeLink, Transport
    from bitscope.vm import VirtualMachine

    link = FakeLink([(b"?", [b"?\rBS001003\r"])], serial_number="U9")
    vm = VirtualMachine(Transport(link), units_path=_units_file(tmp_path, "U9"))
    scope = Scope("/dev/cu.usbserial-U9", vm=vm)
    assert scope.unit_label == "unit 9"
    assert repr(scope) == "<Scope BS001003 \u00b7 U9 (unit 9) on /dev/cu.usbserial-U9>"


def test_an_unknown_serial_is_absolute_on_neither_axis(tmp_path):
    from bitscope.transport import FakeLink, Transport
    from bitscope.vm import VirtualMachine

    link = FakeLink([(b"?", [b"?\rBS001003\r"])], serial_number="UNLISTED")
    vm = VirtualMachine(Transport(link), units_path=_units_file(tmp_path, "U9"))
    scope = Scope(vm=vm)
    assert scope.serial == "UNLISTED"
    assert scope.volts_are_absolute is False
    assert scope.seconds_are_absolute is False


def test_a_capture_uses_the_units_clock(tmp_path, monkeypatch):
    """End to end: the units file's clock reaches a real capture's time axis.

    Nothing is monkeypatched in the capture itself; the exchange is scripted
    byte for byte. Only the register values the scope chooses for the window
    and trigger are taken from a first, spied call, because they are not what
    this test is about.
    """
    from bitscope.capture import plan_capture
    from bitscope.transport import FakeLink, Transport
    from bitscope.vm import VirtualMachine
    from tests.conftest import script_capture

    clock_hz = 40_004_000
    units_path = _units_file(tmp_path, "U9", clock_hz)

    def scope_over(script):
        link = FakeLink(script, serial_number="U9")
        return Scope(vm=VirtualMachine(Transport(link), units_path=units_path)), link

    spied, _ = scope_over([(b"?", [b"?\rBS001003\r"])])
    seen: dict = {}

    def spy(_vm, **kwargs):
        seen.update(kwargs)
        raise _CaptureReachedError

    with monkeypatch.context() as patch:
        patch.setattr("bitscope.scope.capture", spy)
        with pytest.raises(_CaptureReachedError):
            spied.capture()
    model = spied.model
    assert model.get("primary_clock_rate_hz") == clock_hz

    scope, link = scope_over(script_capture(samples=[30_000, 35_000], model=model, **seen))
    trace = scope.capture()["A"]
    assert link.exhausted

    plan = plan_capture(model, period_s=seen["period_s"], nsamples=seen["nsamples"])
    expected_hz = clock_hz / (plan.clock_ticks * plan.clock_scale)
    assert trace.sample_rate_hz == pytest.approx(expected_hz, rel=1e-12)
    # 100 ppm from the 40 MHz fallback, far beyond the tolerance above.
    assert trace.sample_rate_hz != pytest.approx(
        40_000_000 / (plan.clock_ticks * plan.clock_scale), rel=1e-6
    )
    post = trace.seconds[trace.trigger_index :]
    assert np.diff(post) == pytest.approx(1 / expected_hz, rel=1e-9)
    assert trace.seconds_are_absolute is True
    assert scope.seconds_are_absolute is True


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
    # No serial is known and the units file is empty, so the revision's TYPICAL
    # constants apply: the volts axis is not anchored to anything.
    assert scope.calibration.is_absolute is False
    assert link.exhausted


def test_an_injected_machine_is_not_reset():
    """Resetting would discard state a caller deliberately configured."""
    from bitscope.transport import FakeLink, Transport
    from bitscope.vm import VirtualMachine

    link = FakeLink([(b"?", [b"?\rBS001003\r"])])
    Scope(vm=VirtualMachine(Transport(link)))
    assert b"!" not in link.writes


def test_the_widest_window_is_the_default_capture_range():
    """``widest_window_v`` derives from the calibration's full lo_min/hi_max span.

    Its literal equality with the raw converter window predates per-channel
    correction (D-0022): channel A's gain on this model is ``0.99920``, not
    ``1.0``, so the converter window and the corrected one now differ by a few
    millivolts. The corrected expectation, computed the same way the new
    intersection test does, keeps this test asserting the real property ---
    that the window spans the full calibrated range --- rather than a stale
    pre-correction literal.
    """
    from bitscope.transport import FakeLink, Transport
    from bitscope.vm import VirtualMachine

    link = FakeLink([(b"?", [b"?\rBS001003\r"])])
    scope = Scope(vm=VirtualMachine(Transport(link)))
    bottom, top = scope.widest_window_v
    cal = scope.calibration
    raw_bottom, raw_top = cal.window(cal.lo_min, cal.hi_max)
    lows = [scope.correction(n).apply([raw_bottom])[0] for n in ("A", "B")]
    highs = [scope.correction(n).apply([raw_top])[0] for n in ("A", "B")]
    assert (bottom, top) == (pytest.approx(max(lows)), pytest.approx(min(highs)))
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
    expected = scope.calibration.volts_to_register(scope.correction("A").unapply(asked))
    assert seen["trigger_level"] == pytest.approx(expected)


def test_the_default_trigger_level_sits_mid_window(monkeypatch):
    """Defaulting to the middle of the window is right; converting it is the fix."""
    scope, seen = _spying_scope(monkeypatch)
    with pytest.raises(_CaptureReachedError):
        scope.capture(channels=("A",), volts=(-1.0, 4.5))
    cal = scope.calibration
    expected = cal.volts_to_register(scope.correction("A").unapply(1.75))
    assert seen["trigger_level"] == pytest.approx(expected)


def test_the_default_trigger_level_uses_the_achieved_window_on_a_pinning_request(monkeypatch):
    """A pinned request's default sits at the *achieved* window's midpoint.

    ``settings_for`` documents bottom-pinning as supported, not an error: a
    requested window the device cannot reach shifts its bottom to the measured
    clamp. Defaulting from the *requested* window's midpoint instead would not
    just disagree with the achieved one -- for a request wide enough, it can
    fall outside the achievable register range entirely and clamp at the
    floor, which is exactly the silent-timeout failure mode JOURNAL C-26
    documents (see the comment above ``TriggerLevel`` in ``scope.py``).
    """
    scope, seen = _spying_scope(monkeypatch)
    with pytest.raises(_CaptureReachedError):
        scope.capture(channels=("A",), volts=(-10.0, 5.0))
    cal = scope.calibration
    correction = scope.correction("A")
    converter_lo, converter_hi = cal.settings_for(
        correction.unapply(-10.0), correction.unapply(5.0)
    )
    bottom, top = cal.window(converter_lo, converter_hi)
    achieved_level = cal.volts_to_register(
        correction.unapply(sum(correction.apply([bottom, top])) / 2)
    )
    assert seen["trigger_level"] == pytest.approx(achieved_level)
    # The requested window's own midpoint is a different, wrong answer here --
    # confirms this case actually distinguishes the two resolutions.
    requested_level = cal.volts_to_register(correction.unapply((-10.0 + 5.0) / 2))
    assert seen["trigger_level"] != pytest.approx(requested_level)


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
    """Unit 1's own gains reach the scope through its serial and the bench file."""
    from bitscope.transport import FakeLink, Transport
    from bitscope.vm import VirtualMachine
    from tests.conftest import REPO

    link = FakeLink([(b"?", [b"?\rBS001003\r"])], serial_number="BSVXIUHK")
    vm = VirtualMachine(Transport(link), units_path=REPO / "bench" / "units.yaml")
    scope = Scope(vm=vm)
    assert scope.correction("A").is_absolute is True
    assert scope.correction("A").gain == pytest.approx(0.99920)
    assert scope.correction("B").gain == pytest.approx(1.00224)
    assert scope.correction("a").gain == scope.correction("A").gain


def test_one_uncalibrated_channel_does_not_speak_for_the_other(unit1_model):
    """Each channel's ``is_absolute`` is independent, not shared by the device.

    A device-level flag would have let one uncalibrated channel mark the other
    untraceable, or worse, let a calibrated one vouch for it. This only checks
    ``correction()`` and the device-level ``volts_are_absolute`` property; see
    ``test_a_dual_capture_applies_each_channels_correction_independently`` for
    the same guarantee carried through an actual capture.
    """
    from bitscope.calibrate import ChannelCorrection, corrections_for
    from bitscope.transport import FakeLink, Transport
    from bitscope.vm import VirtualMachine

    link = FakeLink([(b"?", [b"?\rBS001003\r"])])
    scope = Scope(vm=VirtualMachine(Transport(link)))
    scope._corrections["A"] = corrections_for(unit1_model)["A"]  # a calibrated unit's channel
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


def _plain_scope():
    """Build a Scope over a fake link, with no capture monkeypatching."""
    from bitscope.transport import FakeLink, Transport
    from bitscope.vm import VirtualMachine

    link = FakeLink([(b"?", [b"?\rBS001003\r"])])
    return Scope(vm=VirtualMachine(Transport(link)))


@pytest.mark.parametrize("kwargs", [{"channels": ("C",)}, {"channels": ("A",), "trigger": "C"}])
def test_a_channel_this_device_lacks_names_what_it_has(kwargs):
    """Pins the error type, which per-channel correction moved (D-0022).

    ``capture()`` used to reach :mod:`bitscope.capture` and be told
    ``ValueError("channels must be from 'A', 'B'")``. The window and trigger
    now go through each channel's correction first, so that check is no longer
    what a bad name meets. The deliberate answer is **KeyError** at this layer:
    ``Scope.correction`` and ``TraceSet.__getitem__`` already raise it for a
    channel that is not there, and a channel name indexes a per-channel
    mapping. ValueError stays for a channel that exists but is used wrongly ---
    see the two tests below.
    """
    with pytest.raises(KeyError, match=r"no channel 'C'.*\['A', 'B'\]"):
        _plain_scope().capture(**kwargs)


def test_a_trigger_on_an_uncaptured_channel_still_explains_itself():
    """'B' exists, so it is a misuse rather than a missing channel: ValueError."""
    with pytest.raises(ValueError, match="not among captured channels"):
        _plain_scope().capture(channels=("A",), trigger="B")


def test_capturing_no_channels_says_so():
    """The GUI relies on this: ChannelPanel refuses to turn the last channel off.

    Taking the window union over no channels otherwise fails inside ``min()``,
    which names neither the argument nor the caller's mistake.
    """
    with pytest.raises(ValueError, match="at least one channel"):
        _plain_scope().capture(channels=())


def _scope_with_fabricated_capture(monkeypatch, counts=(0, 64, 128, 255), model=None):
    """Build a Scope whose ``capture()`` runs the real conversion path.

    Unlike ``_spying_scope``, the injected ``capture`` returns a fabricated
    :class:`~bitscope.capture.CaptureSet` instead of raising, so
    ``Scope.capture()`` runs its per-channel conversion loop for real against
    known counts -- without needing a full register/dump exchange over a
    :class:`~bitscope.transport.FakeLink` to produce one.

    Parameters
    ----------
    monkeypatch : pytest fixture
    counts : sequence of int
        Raw counts every requested channel reports, identically -- so any
        difference between two channels' resulting volts is attributable only
        to their corrections, not to their input.
    model : DeviceModel, optional
        Calibrate the scope from this model instead of the unidentified
        revision's TYPICAL constants (e.g. the ``unit1_model`` fixture).
    """
    from bitscope.capture import CAPTURE_MODES, Capture, CapturePlan, CaptureSet
    from bitscope.transport import FakeLink, Transport
    from bitscope.vm import VirtualMachine

    link = FakeLink([(b"?", [b"?\rBS001003\r"])])
    scope = Scope(vm=VirtualMachine(Transport(link)))
    if model is not None:
        from bitscope.calibrate import calibration_for, corrections_for

        scope._calibration = calibration_for(model)
        scope._corrections = corrections_for(model)

    mode = CAPTURE_MODES[2]  # Analog: one byte per sample, so full_scale == 255
    plan = CapturePlan(
        mode=mode,
        clock_ticks=100,
        clock_scale=1,
        nsamples=len(counts),
        trace_intro=1,
        trace_outro=len(counts) - 2,
        trigger_intro=0,
        trigger_outro=0,
    )

    def fake_capture(_vm, channels=("A",), **_kwargs):
        traces = {
            name.upper(): Capture(
                samples=list(counts),
                cause=TraceStatus.Done,
                plan=plan,
                sample_width=1,
                trigger_index=1,
                sample_rate_sa_per_s=1000.0,
            )
            for name in channels
        }
        return CaptureSet(traces=traces, cause=TraceStatus.Done, plan=plan)

    monkeypatch.setattr("bitscope.scope.capture", fake_capture)
    return scope


def test_a_dual_capture_applies_each_channels_correction_independently(
    monkeypatch, unit1_model
):
    """Per-channel ``is_absolute`` and per-channel gain both reach the ``Trace``.

    A single device-level flag, or converting only through the shared
    converter calibration, would have hidden one or the other.
    """
    from bitscope.calibrate import ChannelCorrection

    scope = _scope_with_fabricated_capture(monkeypatch, model=unit1_model)
    scope._corrections["A"] = ChannelCorrection(gain=2.0, offset_v=0.0, is_absolute=True)
    scope._corrections["B"] = ChannelCorrection(gain=1.0, offset_v=0.0, is_absolute=False)

    traces = scope.capture(channels=("A", "B"))

    assert traces["A"].volts_are_absolute is True
    assert traces["B"].volts_are_absolute is False
    # Identical counts through the same converter window; only the channel's
    # own gain differs, which is what pins correction.apply(cal.counts_to_volts(...)).
    assert np.allclose(traces["A"].volts, 2.0 * traces["B"].volts)


def test_a_dual_capture_reports_each_channels_window_in_its_own_volts(monkeypatch):
    """``Trace.window_v`` is that channel's own input volts, not the shared window.

    Reverting to ``window_v=(bottom, top)`` -- the raw converter-volts window --
    would leave every other test in this suite green, since none of them reads
    ``window_v`` off a real capture. Two channels with clearly different gains,
    rather than the real model's 0.08 %, make a regression to the shared window
    unmissable.
    """
    from bitscope.calibrate import ChannelCorrection

    scope = _scope_with_fabricated_capture(monkeypatch)
    scope._corrections["A"] = ChannelCorrection(gain=2.0, offset_v=0.0, is_absolute=True)
    scope._corrections["B"] = ChannelCorrection(gain=1.0, offset_v=0.0, is_absolute=False)

    traces = scope.capture(channels=("A", "B"), volts=(-1.0, 4.5))

    bottom, top = traces["B"].window_v  # gain 1.0, offset 0.0: passes through unchanged
    assert traces["A"].window_v == pytest.approx((2.0 * bottom, 2.0 * top))
    assert traces["A"].window_v != pytest.approx(traces["B"].window_v)


def test_the_trigger_level_is_corrected_for_the_triggering_channel(monkeypatch):
    """The comparator taps the signal after the channel's front end.

    A level named in input volts must travel back through that channel's
    correction before it becomes a converter register value.
    """
    scope, seen = _spying_scope(monkeypatch)
    with pytest.raises(_CaptureReachedError):
        scope.capture(channels=("A", "B"), volts=(-1.0, 4.5), trigger="B", trigger_level_v=1.60)
    expected = scope.calibration.volts_to_register(scope.correction("B").unapply(1.60))
    assert seen["trigger_level"] == pytest.approx(expected)


def test_the_trigger_level_defaults_to_the_first_captured_channel(monkeypatch):
    scope, seen = _spying_scope(monkeypatch)
    with pytest.raises(_CaptureReachedError):
        scope.capture(channels=("A",), volts=(-1.0, 4.5), trigger_level_v=1.60)
    expected = scope.calibration.volts_to_register(scope.correction("A").unapply(1.60))
    assert seen["trigger_level"] == pytest.approx(expected)


# -- window selection -------------------------------------------------------


def test_the_window_covers_every_captured_channel(monkeypatch):
    """The window must cover every channel being captured.

    ``volts=`` is in input volts; ConverterLo/Hi are in converter volts, and
    the channels map between them differently. Selecting for one channel could
    clip the other, so the window is the union over those captured.
    """
    scope, seen = _spying_scope(monkeypatch)
    with pytest.raises(_CaptureReachedError):
        scope.capture(channels=("A", "B"), volts=(-1.0, 4.5))
    cal = scope.calibration
    lows = [scope.correction(n).unapply(-1.0) for n in ("A", "B")]
    highs = [scope.correction(n).unapply(4.5) for n in ("A", "B")]
    expected_lo, expected_hi = cal.settings_for(min(lows), max(highs))
    assert seen["converter_lo"] == pytest.approx(expected_lo)
    assert seen["converter_hi"] == pytest.approx(expected_hi)


def test_a_single_channel_window_uses_only_that_channel(monkeypatch):
    scope, seen = _spying_scope(monkeypatch)
    with pytest.raises(_CaptureReachedError):
        scope.capture(channels=("B",), volts=(-1.0, 4.5))
    cal = scope.calibration
    expected_lo, expected_hi = cal.settings_for(
        scope.correction("B").unapply(-1.0), scope.correction("B").unapply(4.5)
    )
    assert seen["converter_lo"] == pytest.approx(expected_lo)
    assert seen["converter_hi"] == pytest.approx(expected_hi)


def test_the_widest_window_is_selectable_on_every_channel():
    """The offered window must be selectable on every channel.

    Each channel maps the converter window to slightly different input volts,
    so the bound has to be achievable on all of them: the intersection, being
    the highest bottom and the lowest top.
    """
    from bitscope.transport import FakeLink, Transport
    from bitscope.vm import VirtualMachine

    link = FakeLink([(b"?", [b"?\rBS001003\r"])])
    scope = Scope(vm=VirtualMachine(Transport(link)))
    cal = scope.calibration
    bottom, top = cal.window(cal.lo_min, cal.hi_max)
    lows = [scope.correction(n).apply([bottom])[0] for n in ("A", "B")]
    highs = [scope.correction(n).apply([top])[0] for n in ("A", "B")]
    assert scope.widest_window_v == (pytest.approx(max(lows)), pytest.approx(min(highs)))


def _broken_units_file(tmp_path):
    path = tmp_path / "units.yaml"
    path.write_text("schema: bitscope-units/1\nunits:\n  U9: [not, a, mapping\n")
    return path


def test_a_failed_open_closes_the_link_it_opened(monkeypatch, tmp_path):
    """A units-file error during construction must not leak the port."""
    from bitscope import UnitsFileError
    from bitscope.transport import FakeLink

    link = FakeLink([(b"!", [b"!"]), (b"?", [b"?\rBS001003\r"])], serial_number="U9")
    monkeypatch.setattr("bitscope.scope.SerialLink", lambda port: link)
    monkeypatch.setenv("BITSCOPE_UNITS", str(_broken_units_file(tmp_path)))
    with pytest.raises(UnitsFileError):
        Scope("/dev/cu.usbserial-U9")
    assert link.closed


def test_a_failed_open_leaves_an_injected_vm_to_its_owner(tmp_path):
    from bitscope import UnitsFileError
    from bitscope.transport import FakeLink, Transport
    from bitscope.vm import VirtualMachine

    link = FakeLink([(b"?", [b"?\rBS001003\r"])], serial_number="U9")
    vm = VirtualMachine(Transport(link), units_path=_broken_units_file(tmp_path))
    with pytest.raises(UnitsFileError):
        Scope(vm=vm)
    assert not link.closed


def test_an_untriggered_shot_capture_has_a_uniform_time_axis_at_the_pre_trigger_rate(
    monkeypatch,
):
    """The axis of a timed-out shot capture is spaced at the rate it really had.

    It was spaced at the requested rate, compressing it 2x at 10 MSa/s and 4x
    at 20 (measured 2026-12-18; JOURNAL C-46).
    """
    from bitscope.transport import FakeLink, Transport
    from bitscope.vm import VirtualMachine
    from tests.conftest import script_capture

    request = dict(duration_s=0.4e-3, samples=4000, timeout_s=0.05)
    probe = Scope(vm=VirtualMachine(Transport(FakeLink([(b"?", [b"?\rBS001003\r"])]))))
    seen: dict = {}

    def spy(_vm, **kwargs):
        seen.update(kwargs)
        raise _CaptureReachedError

    with monkeypatch.context() as patch:
        patch.setattr("bitscope.scope.capture", spy)
        with pytest.raises(_CaptureReachedError):
            probe.capture(**request)

    link = FakeLink(
        script_capture(samples=[128], model=probe.model, cause=TraceStatus.Auto, **seen)
    )
    trace = Scope(vm=VirtualMachine(Transport(link))).capture(**request)["A"]
    assert link.exhausted

    clock_hz = probe.model.get("primary_clock_rate_hz")
    assert trace.cause is TraceStatus.Auto
    assert trace.uniformly_sampled
    assert np.diff(trace.seconds) == pytest.approx(8 / clock_hz, rel=1e-9)
    volts, rate = trace.uniform_span()
    assert len(volts) == len(trace) and rate == pytest.approx(clock_hz / 8, rel=1e-12)


# -- logic capture ------------------------------------------------------------


def test_a_time_axis_with_a_separate_rate_switch():
    """LogicShot changes rate after the edge, not at it (measured 2026-12-19)."""
    t = time_axis(
        10,
        trigger_index=4,
        sample_rate_hz=1000.0,
        pre_trigger_sample_rate_hz=500.0,
        rate_switch_index=6,
    )
    assert t[4] == 0.0
    assert t[6] == pytest.approx(4e-3)  # two samples at the pre-trigger rate
    assert t[9] == pytest.approx(7e-3)
    assert t[0] == pytest.approx(-8e-3)
    same = time_axis(
        8, trigger_index=4, sample_rate_hz=1000.0, pre_trigger_sample_rate_hz=500.0
    )
    switched_at_edge = time_axis(
        8,
        trigger_index=4,
        sample_rate_hz=1000.0,
        pre_trigger_sample_rate_hz=500.0,
        rate_switch_index=4,
    )
    assert np.array_equal(same, switched_at_edge)  # analog is unchanged


def _logic_scope(cause=TraceStatus.Done, data=(0x42, 0x43), **kwargs):
    """Return a Scope over a fake link scripted for one capture_logic call."""
    from bitscope.transport import FakeLink, Transport
    from bitscope.vm import VirtualMachine
    from tests.conftest import script_logic_capture

    low = {
        "period_s": kwargs.get("duration_s", 1e-3),
        "nsamples": kwargs.get("samples", 1000),
    }
    low.update({k: v for k, v in kwargs.items() if k not in ("duration_s", "samples")})
    link = FakeLink(script_logic_capture(samples=list(data), cause=cause, **low))
    return Scope(vm=VirtualMachine(Transport(link))), link


def test_a_logic_trace_unpacks_each_pin():
    scope, link = _logic_scope(trigger="L0")
    trace = scope.capture_logic(trigger="L0")
    assert link.exhausted
    assert list(trace.pin("L0")[:2]) == [0, 1]
    assert list(trace.pin("L1")[:2]) == [1, 1]
    assert list(trace.pin("L6")[:2]) == [1, 1]
    for name in ("L2", "L3", "L4", "L5", "L7"):
        assert not trace.pin(name).any()
    assert np.array_equal(trace.pin("l0"), trace.pin("L0"))
    assert trace.pins == ("L0", "L1", "L2", "L3", "L4", "L5", "L6", "L7")
    assert len(trace) == 1000
    with pytest.raises(KeyError, match="L7"):
        trace.pin("L8")


def test_a_logic_trace_seconds_are_zero_at_the_trigger():
    scope, _link = _logic_scope(trigger="L0")
    trace = scope.capture_logic(trigger="L0")
    assert trace.triggered
    assert trace.seconds[trace.trigger_index] == 0.0
    after = np.diff(trace.seconds[trace.trigger_index :])
    assert after == pytest.approx(1 / trace.sample_rate_hz, rel=1e-9)


def test_an_untriggered_logic_trace_has_no_trigger_index():
    scope, _link = _logic_scope(cause=TraceStatus.Auto, trigger="L0")
    trace = scope.capture_logic(trigger="L0")
    assert trace.trigger_index is None
    assert not trace.triggered
    assert trace.seconds[0] == 0.0


def test_free_run_reports_no_trigger_whatever_the_device_says():
    scope, _link = _logic_scope(cause=TraceStatus.Done)
    trace = scope.capture_logic()
    assert not trace.triggered
    assert trace.trigger_index is None
    assert trace.cause is TraceStatus.Done


def test_a_triggered_logic_shot_trace_spans_only_the_post_switch_part():
    clock_hz = 40_000_000
    duration = 2 * 4000 / clock_hz
    scope, _link = _logic_scope(trigger="L0", duration_s=duration, samples=4000)
    trace = scope.capture_logic(trigger="L0", duration_s=duration, samples=4000)
    assert not trace.uniformly_sampled
    assert trace.rate_switch_index == trace.trigger_index + 4
    span, rate = trace.uniform_span()
    assert len(span) == len(trace) - trace.rate_switch_index
    assert rate == trace.sample_rate_hz
    # Samples between the edge and the switch are at the pre-trigger rate.
    step = trace.seconds[trace.trigger_index + 1] - trace.seconds[trace.trigger_index]
    assert step == pytest.approx(1 / trace.pre_trigger_sample_rate_hz, rel=1e-9)


# -- repeated logic capture and the host-side hold-off --------------------------


class _FakeTime:
    """A clock that moves only when told: by sleep() or by a capture."""

    def __init__(self):
        self.now = 0.0
        self.sleeps: list[float] = []

    def monotonic(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


def _repeating_scope(monkeypatch, causes, capture_s=0.06, status_s=0.02):
    """Return a Scope whose capture_logic yields scripted traces, and its clock."""
    from bitscope.scope import LogicTrace
    from bitscope.transport import FakeLink, Transport
    from bitscope.vm import VirtualMachine

    fake_time = _FakeTime()
    monkeypatch.setattr("bitscope.scope.time", fake_time)
    scope = Scope(vm=VirtualMachine(Transport(FakeLink([(b"?", [b"?\rBS001003\r"])]))))
    queue = list(causes)
    calls: list[dict] = []

    def fake_capture_logic(**kwargs):
        calls.append(kwargs)
        cause = queue.pop(0)
        index = 250 if cause is TraceStatus.Done else None
        # The status reply arrives status_s in; the dump takes the rest.
        completed = fake_time.now + status_s
        fake_time.now += capture_s
        return LogicTrace(
            samples=np.zeros(1000, dtype=np.uint8),
            seconds=time_axis(1000, index, 1e6),
            sample_rate_hz=1e6,
            trigger_index=index,
            cause=cause,
            completed_monotonic_s=completed,
        )

    monkeypatch.setattr(scope, "capture_logic", fake_capture_logic)
    return scope, fake_time, calls


def test_repeated_capture_waits_out_the_hold_off_after_a_trigger(monkeypatch):
    done = TraceStatus.Done
    scope, fake_time, calls = _repeating_scope(monkeypatch, [done, done])
    traces = list(scope.capture_logic_repeatedly(holdoff_s=0.5, count=2, trigger="L0"))
    assert len(traces) == 2
    assert all(call["trigger"] == "L0" for call in calls)
    # The trigger was 749 us before the status reply, which came 40 ms before
    # the dump finished; the hold-off counts from the trigger, not the dump.
    assert fake_time.sleeps == [pytest.approx(0.5 - 0.04 - 749e-6, abs=1e-9)]


def test_a_timed_out_capture_starts_no_hold_off_window(monkeypatch):
    done, auto = TraceStatus.Done, TraceStatus.Auto
    scope, fake_time, _calls = _repeating_scope(monkeypatch, [done, auto, done])
    list(scope.capture_logic_repeatedly(holdoff_s=0.5, count=3, trigger="L0"))
    # Only the window after the first trigger; the Auto capture opened none.
    assert fake_time.sleeps == [pytest.approx(0.5 - 0.04 - 749e-6, abs=1e-9)]


def test_zero_hold_off_never_sleeps(monkeypatch):
    done = TraceStatus.Done
    scope, fake_time, _calls = _repeating_scope(monkeypatch, [done] * 3)
    list(scope.capture_logic_repeatedly(count=3, trigger="L0"))
    assert fake_time.sleeps == []


def test_count_stops_the_iteration(monkeypatch):
    scope, _fake_time, calls = _repeating_scope(monkeypatch, [TraceStatus.Done] * 5)
    assert len(list(scope.capture_logic_repeatedly(count=3, trigger="L0"))) == 3
    assert len(calls) == 3


def test_hold_off_without_a_trigger_is_refused(monkeypatch):
    scope, _fake_time, calls = _repeating_scope(monkeypatch, [])
    with pytest.raises(ValueError, match="trigger"):
        scope.capture_logic_repeatedly(holdoff_s=0.1)
    assert calls == []


def test_a_negative_hold_off_is_refused(monkeypatch):
    scope, _fake_time, _calls = _repeating_scope(monkeypatch, [])
    with pytest.raises(ValueError, match="holdoff_s"):
        scope.capture_logic_repeatedly(holdoff_s=-0.1, trigger="L0")


# -- uniform_span returns the longer evenly sampled run -------------------------


def test_a_split_trace_spans_its_pre_trigger_part_when_that_is_longer():
    trace = make_trace(volts=[0.0, 1.0, 2.0, 3.0], pre_trigger_sample_rate_hz=500.0)
    late = Trace(
        channel=trace.channel,
        volts=trace.volts,
        seconds=trace.seconds,
        counts=trace.counts,
        sample_rate_hz=trace.sample_rate_hz,
        trigger_index=3,
        cause=trace.cause,
        window_v=trace.window_v,
        pre_trigger_sample_rate_hz=500.0,
    )
    volts, rate = late.uniform_span()
    assert list(volts) == [0.0, 1.0, 2.0]
    assert rate == 500.0


def test_a_logic_shot_trace_spans_its_pre_switch_part_when_that_is_longer():
    from bitscope.scope import LogicTrace

    trace = LogicTrace(
        samples=np.arange(10, dtype=np.uint8),
        seconds=np.zeros(10),
        sample_rate_hz=40e6,
        trigger_index=6,
        cause=TraceStatus.Done,
        pre_trigger_sample_rate_hz=10e6,
        rate_switch_index=10,  # trigger_position=1.0: nothing after the switch
    )
    span, rate = trace.uniform_span()
    assert len(span) == 10
    assert rate == 10e6
