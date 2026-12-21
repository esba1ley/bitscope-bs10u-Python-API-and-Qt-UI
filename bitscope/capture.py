"""Triggered analog capture.

Phase 3 deliberately stops at **raw sample counts**. No conversion to volts
happens here, so that a capture bug and a calibration bug cannot be mistaken for
one another. Voltage conversion is Phase 4.

The mode enumerations and the capture-mode table are **derived data**, inherited
from ``jonathanhogg/scopething`` (Copyright (c) 2016, Jonathan Hogg;
BSD 2-Clause). See ``THIRD_PARTY_NOTICES.md``. Every entry was established
against a BS05 and is provisional for the BS10U until exercised on the bench.

A note on time
--------------
The device settings this module computes --- ``ClockTicks`` and ``ClockScale``
--- are exact: they are integers written to registers. The *sample rate in
hertz* derived from them is only as good as ``primary_clock_rate_hz``, which is
a per-unit constant: trusted only for a unit whose clock has been measured, and
otherwise the vendor nominal. :class:`Capture` therefore reports both, and says
which is which. Verifying the rate needs a frequency reference independent of
the device's own oscillator; the built-in waveform generator runs from that same
clock and cannot settle it.
"""

from __future__ import annotations

import dataclasses
import math
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from enum import IntEnum
from typing import TYPE_CHECKING

from bitscope.errors import BitScopeError

if TYPE_CHECKING:
    from bitscope.models import DeviceModel
    from bitscope.vm import VirtualMachine


class ConfigurationError(BitScopeError):
    """No capture configuration satisfies the requested parameters."""


class TraceMode(IntEnum):
    """Capture engine trace modes."""

    Analog = 0
    Mixed = 1
    AnalogChop = 2
    MixedChop = 3
    AnalogFast = 4
    MixedFast = 5
    AnalogFastChop = 6
    MixedFastChop = 7
    AnalogShot = 11
    MixedShot = 12
    LogicShot = 13
    Logic = 14
    LogicFast = 15
    AnalogShotChop = 16
    MixedShotChop = 17
    Macro = 18
    MacroChop = 19


class BufferMode(IntEnum):
    """How the capture buffer is partitioned between channels."""

    Single = 0
    Chop = 1
    Dual = 2
    ChopDual = 3
    Macro = 4
    MacroChop = 5


class DumpMode(IntEnum):
    """How samples are formatted when dumped."""

    Raw = 0
    Burst = 1
    Summed = 2
    MinMax = 3
    AndOr = 4
    Native = 5
    Filter = 6
    Span = 7


class SpockOption(IntEnum):
    """Bits of the capture engine's option register."""

    TriggerInvert = 0x40
    TriggerSourceA = 0x00
    TriggerSourceB = 0x04
    TriggerSwap = 0x02
    TriggerTypeSampledAnalog = 0x00
    TriggerTypeHardwareComparator = 0x01


class KitchenSinkA(IntEnum):
    """Comparator enables."""

    ChannelAComparatorEnable = 0x80
    ChannelBComparatorEnable = 0x40


class KitchenSinkB(IntEnum):
    """Analog filter and waveform generator enables."""

    AnalogFilterEnable = 0x80
    WaveformGeneratorEnable = 0x40


class TraceStatus(IntEnum):
    """Why a trace stopped."""

    Done = 0x00
    """Triggered normally."""

    Auto = 0x01
    """Timed out and captured anyway."""

    Wait = 0x02
    """Still waiting for the trigger."""

    Stop = 0x03
    """Cancelled."""


@dataclass(frozen=True)
class CaptureMode:
    """One usable combination of trace mode, clock range and buffer layout.

    Parameters
    ----------
    trace_mode : TraceMode
        Mode written to ``TraceMode``.
    clock_low, clock_high : int
        Inclusive bounds on ``ClockTicks`` for which this mode is valid.
    clock_divide : int
        Largest usable ``ClockScale``; 1 means the divider is unavailable.
    analog_channels : int
        Number of analog channels this mode captures.
    sample_width : int
        Bytes per sample in the dump.
    logic_channels : bool
        Whether logic channels are captured.
    buffer_mode : BufferMode
        Value written to ``BufferMode``.
    pre_trigger_clock_ticks : int or None
        Ticks the device actually uses *before* the trigger, when that differs
        from the programmed value. ``None`` means the whole record is sampled
        uniformly, which is true of every mode except the shot modes. See
        :meth:`CapturePlan.pre_trigger_sample_period_s`.
    slot_samples : int or None
        Ring size, in samples, of each of this mode's buffer slots, when it is
        not the whole buffer. Mixed modes keep analog and logic in separate
        6144-sample rings (measured 2026-12-20); ``None`` means the whole
        buffer, ``capture_buffer_bytes / sample_width``.
    """

    trace_mode: TraceMode
    clock_low: int
    clock_high: int
    clock_divide: int
    analog_channels: int
    sample_width: int
    logic_channels: bool
    buffer_mode: BufferMode
    pre_trigger_clock_ticks: int | None = None
    slot_samples: int | None = None


#: Samples in each ring of a mixed capture, the analog slot (one channel, or
#: two chopped at half each) and the logic slot alike. See ARCHITECTURE,
#: "Mixed capture, measured".
MIXED_SLOT_SAMPLES = 6144

#: Capture modes in preference order, each with its tick range as measured on
#: unit 1 (logic: ARCHITECTURE, "Logic capture, measured"; mixed: "Mixed
#: capture, measured").
CAPTURE_MODES: tuple[CaptureMode, ...] = (
    CaptureMode(TraceMode.Macro, 40, 16384, 1, 1, 2, False, BufferMode.Macro),
    CaptureMode(TraceMode.MacroChop, 40, 16384, 1, 2, 2, False, BufferMode.MacroChop),
    CaptureMode(TraceMode.Analog, 15, 40, 16383, 1, 1, False, BufferMode.Single),
    CaptureMode(TraceMode.AnalogChop, 13, 40, 16383, 2, 1, False, BufferMode.Chop),
    CaptureMode(TraceMode.AnalogFast, 8, 14, 1, 1, 1, False, BufferMode.Single),
    CaptureMode(TraceMode.AnalogFastChop, 8, 40, 1, 2, 1, False, BufferMode.Chop),
    CaptureMode(
        TraceMode.AnalogShot,
        2,
        5,
        1,
        1,
        1,
        False,
        BufferMode.Single,
        pre_trigger_clock_ticks=8,
    ),
    CaptureMode(
        TraceMode.AnalogShotChop,
        4,
        5,
        1,
        2,
        1,
        False,
        BufferMode.Chop,
        pre_trigger_clock_ticks=8,
    ),
    # Mixed modes: analog and logic in one capture. The logic record runs at
    # the device rate, each analog channel at that over the channel count.
    # ClockScale measured exact at 2, 10 and 100 in Mixed and MixedChop.
    CaptureMode(
        TraceMode.Mixed,
        15,
        40,
        16383,
        1,
        1,
        True,
        BufferMode.Dual,
        slot_samples=MIXED_SLOT_SAMPLES,
    ),
    CaptureMode(
        TraceMode.MixedChop,
        15,
        40,
        16383,
        2,
        1,
        True,
        BufferMode.ChopDual,
        slot_samples=MIXED_SLOT_SAMPLES,
    ),
    CaptureMode(
        TraceMode.MixedFast,
        8,
        14,
        1,
        1,
        1,
        True,
        BufferMode.Dual,
        slot_samples=MIXED_SLOT_SAMPLES,
    ),
    CaptureMode(
        TraceMode.MixedFastChop,
        8,
        40,
        1,
        2,
        1,
        True,
        BufferMode.ChopDual,
        slot_samples=MIXED_SLOT_SAMPLES,
    ),
    CaptureMode(
        TraceMode.MixedShot,
        2,
        5,
        1,
        1,
        1,
        True,
        BufferMode.Dual,
        pre_trigger_clock_ticks=8,
        slot_samples=MIXED_SLOT_SAMPLES,
    ),
    CaptureMode(
        TraceMode.MixedShotChop,
        4,
        5,
        1,
        2,
        1,
        True,
        BufferMode.ChopDual,
        pre_trigger_clock_ticks=8,
        slot_samples=MIXED_SLOT_SAMPLES,
    ),
    # No ClockScale in any logic mode (vendor PreScale 1), so Logic's slowest
    # rate is 40 MHz / 16384. One tick below a mode's floor the device
    # returns plausible garbage, not an error: the limits are load-bearing.
    CaptureMode(TraceMode.Logic, 5, 16384, 1, 0, 1, True, BufferMode.Single),
    CaptureMode(TraceMode.LogicFast, 4, 4, 1, 0, 1, True, BufferMode.Single),
    CaptureMode(
        TraceMode.LogicShot,
        1,
        3,
        1,
        0,
        1,
        True,
        BufferMode.Single,
        pre_trigger_clock_ticks=4,
    ),
)


@dataclass(frozen=True)
class CapturePlan:
    """A resolved capture configuration, before anything is written.

    Separating planning from execution means the arithmetic --- which is where
    the subtle errors live --- is testable without an instrument.

    Parameters
    ----------
    mode : CaptureMode
        Chosen capture mode.
    clock_ticks : int
        Value for ``ClockTicks``. Exact.
    clock_scale : int
        Value for ``ClockScale``. Exact.
    nsamples : int
        Total samples the device will capture.
    trace_intro, trace_outro : int
        Pre- and post-trigger sample counts.
    trigger_intro, trigger_outro : int
        Edge filter counts, in samples.
    """

    mode: CaptureMode
    clock_ticks: int
    clock_scale: int
    nsamples: int
    trace_intro: int
    trace_outro: int
    trigger_intro: int
    trigger_outro: int

    @property
    def trigger_sample(self) -> int:
        """Index, within the captured record, of the edge that caused the trigger.

        **Not** ``trace_intro``. The record tiles as ``trace_intro``, the edge
        filter ``trigger_intro``, the filter ``trigger_outro``, then
        ``trace_outro``; the device declares its trigger only once the edge
        filter has run, so the edge itself sits at
        ``trace_intro + trigger_intro``. :func:`plan_capture` shortens
        ``trace_intro`` by exactly ``trigger_intro`` so that the edge lands at
        the position the caller asked for, which means ``trace_intro`` on its
        own is always early by the filter length.

        Reporting ``trace_intro`` as the trigger index put every trace's
        ``t = 0`` eight samples before the edge. See JOURNAL C-24.

        **Logic modes are the reverse**, measured 2026-12-19: the edge lands
        *before* ``trace_intro``, by the outro filter, at
        ``trace_intro - trigger_outro``. See ARCHITECTURE, "Logic capture,
        measured".
        """
        if self.mode.logic_channels:
            return self.trace_intro - self.trigger_outro
        return self.trace_intro + self.trigger_intro

    @property
    def rate_switch_sample(self) -> int:
        """Index where a shot mode changes from its pre-trigger rate.

        Analog shot modes switch at the edge (JOURNAL C-30). LogicShot switches
        at ``trace_intro``, ``trigger_outro`` samples *after* the edge, so the
        filter's samples are taken at the slow rate (measured 2026-12-19).
        Meaningful only for a shot mode that triggered.
        """
        if self.mode.logic_channels:
            return self.trace_intro
        return self.trigger_sample

    def pre_trigger_sample_period_s(self, primary_clock_rate_hz: float) -> float | None:
        """Seconds per sample *before* the trigger, or ``None`` if it matches.

        Shot modes fill the circular pre-trigger buffer at a fixed rate the
        device can sustain --- measured as ``primary_clock / 8`` for every
        AnalogShot tick value from 2 to 5, and ``/ 4`` for LogicShot at 1 to
        3 --- and only burst at the requested
        rate once triggered; if they never trigger, the whole record is at
        this rate. Every other mode samples the whole record uniformly and
        returns ``None`` here.

        Like :meth:`sample_period_s` this is the device-level period; the
        caller multiplies by the channel count for chopped captures.
        """
        ticks = self.mode.pre_trigger_clock_ticks
        if ticks is None:
            return None
        return ticks / primary_clock_rate_hz

    def sample_period_s(self, primary_clock_rate_hz: float) -> float:
        """Seconds per sample, given a primary clock rate.

        The result inherits the uncertainty of ``primary_clock_rate_hz``.
        """
        return self.clock_ticks * self.clock_scale / primary_clock_rate_hz


@dataclass
class Capture:
    """The result of one capture.

    Parameters
    ----------
    samples : list of int
        Raw device counts, in acquisition order. **Not volts** --- see the
        module docstring.
    cause : TraceStatus
        Why the trace stopped.
    plan : CapturePlan
        The configuration used.
    sample_width : int
        Bytes per raw sample, 1 or 2.
    trigger_index : int or None
        Index of the triggering edge, or ``None`` if the capture timed out.
        See :attr:`CapturePlan.trigger_sample` --- it is deliberately not
        ``trace_intro``.
        Index of the trigger point, or ``None`` if the trace did not trigger.
    clock_ticks, clock_scale : int
        Exact device timebase settings, repeated here for convenience.
    sample_rate_sa_per_s : float or None
        Derived sample rate. ``None`` when the primary clock rate is not
        established for this model.
    sample_rate_is_verified : bool
        False unless this unit's ``primary_clock_rate_hz`` is trusted.
    pre_trigger_sample_rate_sa_per_s : float or None
        Rate the samples *before* the trigger were acquired at, when it differs
        from :attr:`sample_rate_sa_per_s`. ``None`` means the record is
        uniformly sampled. Only the shot modes set it, and only when they
        trigger: a shot capture that times out is uniform at the pre-trigger
        rate, which :attr:`sample_rate_sa_per_s` then reports. See
        :meth:`CapturePlan.pre_trigger_sample_period_s`.
    rate_switch_index : int or None
        Index where the record changes from the pre-trigger rate to
        :attr:`sample_rate_sa_per_s`, for a shot capture that triggered;
        ``None`` when uniformly sampled. Analog switches at the edge, LogicShot
        ``trigger_outro`` samples after it (:attr:`CapturePlan.rate_switch_sample`).
    completed_monotonic_s : float or None
        Host ``time.monotonic()`` when the device reported the trace complete,
        before the dump. Set by :func:`capture_logic`, for timing a hold-off.
    """

    samples: list[int]
    cause: TraceStatus
    plan: CapturePlan
    sample_width: int
    trigger_index: int | None = None
    clock_ticks: int = 0
    clock_scale: int = 0
    sample_rate_sa_per_s: float | None = None
    sample_rate_is_verified: bool = False
    pre_trigger_sample_rate_sa_per_s: float | None = None
    notes: list[str] = field(default_factory=list)
    rate_switch_index: int | None = None
    completed_monotonic_s: float | None = None

    def __len__(self) -> int:
        """Return the number of samples captured."""
        return len(self.samples)

    @property
    def uniformly_sampled(self) -> bool:
        """Whether one sample rate describes the whole record.

        False for shot-mode captures, whose pre-trigger region is acquired at a
        fixed rate regardless of the one requested. Anything assuming uniform
        spacing --- an FFT above all --- must use only part of such a record.
        """
        return self.pre_trigger_sample_rate_sa_per_s is None

    @property
    def full_scale(self) -> int:
        """Largest representable raw sample value for this capture's width."""
        return (1 << (8 * self.sample_width)) - 1


@dataclass(frozen=True)
class CaptureSet:
    """Captures from one or more channels, acquired together.

    Parameters
    ----------
    traces : dict of str to Capture
        Per-channel results, keyed ``"A"`` / ``"B"``.
    cause : TraceStatus
        Why the trace stopped. Shared by every channel in the set.
    plan : CapturePlan
        The configuration used.
    """

    traces: dict[str, Capture]
    cause: TraceStatus
    plan: CapturePlan

    def __getitem__(self, channel: str) -> Capture:
        """Return one channel's capture."""
        return self.traces[channel.upper()]

    def __iter__(self):
        """Iterate channel names."""
        return iter(self.traces)

    def __len__(self) -> int:
        """Return the number of channels captured."""
        return len(self.traces)

    @property
    def channels(self) -> list[str]:
        """Channel names present, in order."""
        return sorted(self.traces)


def plan_capture(
    model: DeviceModel,
    period_s: float,
    nsamples: int,
    analog_channels: int = 1,
    trigger_position: float = 0.25,
    hair_trigger: bool = False,
    edge_triggered: bool = True,
    logic: bool = False,
    trigger_idle_s: float | None = None,
) -> CapturePlan:
    """Choose a capture mode and timebase for a requested window.

    Parameters
    ----------
    model : DeviceModel
        Device constants. Uses ``primary_clock_rate_hz`` and
        ``capture_buffer_bytes``.
    period_s : float
        Requested capture window in seconds.
    nsamples : int
        Requested sample count. The returned plan may hold fewer, bounded by
        the capture buffer.
    analog_channels : int
        Number of analog channels: 1 or 2, or 0 for a pure logic capture.
    trigger_position : float
        Fraction of the window captured before the trigger, 0 to 1.
    hair_trigger : bool
        Use the shorter edge filter.
    edge_triggered : bool
        False for level triggering, which needs no pre-trigger filter.
    logic : bool
        Capture the eight logic inputs, alone (``analog_channels=0``) or
        with 1 or 2 analog channels in a mixed mode. ``nsamples`` then counts
        logic samples; each analog channel gets ``nsamples / analog_channels``.
    trigger_idle_s : float, optional
        Logic only: how long the trigger pattern must have been absent before
        it counts (``TriggerIntro``). Rounded up to whole sample pairs, at
        least 4 samples; ``None`` gives 4. Ignored for analog plans.

    Returns
    -------
    CapturePlan
        A configuration that fits the buffer.

    Raises
    ------
    ConfigurationError
        If no mode can satisfy the request.
    """
    if not logic and not analog_channels:
        raise ConfigurationError(
            "nothing to capture: analog_channels=0 and logic=False. Ask for 1 or 2 "
            "analog channels, or logic=True"
        )
    clock_rate = model.get("primary_clock_rate_hz")
    if not clock_rate:
        raise ConfigurationError(
            f"no primary clock rate known for {model.revision}; cannot plan a timebase"
        )
    clock_period = 1.0 / clock_rate
    buffer_bytes = model.get("capture_buffer_bytes")
    if not buffer_bytes:
        raise ConfigurationError(f"no capture buffer size known for {model.revision}")

    for mode in CAPTURE_MODES:
        if mode.analog_channels != analog_channels or mode.logic_channels != logic:
            continue
        ticks = round(period_s / clock_period / nsamples)
        clock_scale = 1

        if ticks > mode.clock_high and mode.clock_divide > 1:
            clock_scale = min(
                mode.clock_divide,
                math.ceil(period_s / clock_period / nsamples / mode.clock_high),
            )
            ticks = round(period_s / clock_period / nsamples / clock_scale)
            if ticks <= mode.clock_low:
                continue
        elif ticks < mode.clock_low:
            continue
        ticks = min(ticks, mode.clock_high)

        actual = round(period_s / clock_period / ticks / clock_scale)
        if analog_channels == 2:
            actual -= actual % 2
        buffer_width = mode.slot_samples or buffer_bytes // mode.sample_width
        if actual > buffer_width or actual <= 0:
            continue

        if mode.logic_channels:
            rate = 1.0 / (clock_period * ticks * clock_scale)
            return _plan_logic_trigger(
                mode, ticks, clock_scale, actual, rate, trigger_position, trigger_idle_s
            )

        trigger_outro = 4 if hair_trigger else 8
        trigger_intro = trigger_outro if edge_triggered else 0
        trigger_samples = min(max(0, int(actual * trigger_position)), actual)
        return CapturePlan(
            mode=mode,
            clock_ticks=ticks,
            clock_scale=clock_scale,
            nsamples=actual,
            trace_intro=max(0, trigger_samples - trigger_intro),
            trace_outro=max(0, actual - trigger_samples - trigger_outro),
            trigger_intro=trigger_intro,
            trigger_outro=trigger_outro,
        )

    raise ConfigurationError(
        f"no capture mode fits {nsamples} samples over {period_s} s "
        f"on {analog_channels} analog channel(s)"
    )


#: Logic trigger filter limits, in samples. ``TriggerIntro`` is 16 bits of
#: sample pairs; below 2 pairs the edge placement is not repeatable (measured
#: 2026-12-19, ARCHITECTURE "Logic capture, measured").
LOGIC_TRIGGER_INTRO_MIN = 4
LOGIC_TRIGGER_INTRO_MAX = 2 * 0xFFFF
#: Logic's outro filter. Short, because logic edges are clean and an 8-sample
#: filter would clip a 115200-baud start bit at 1 MSa/s.
LOGIC_TRIGGER_OUTRO = 4


def _plan_logic_trigger(
    mode: CaptureMode,
    ticks: int,
    clock_scale: int,
    actual: int,
    rate_sa_per_s: float,
    trigger_position: float,
    trigger_idle_s: float | None,
) -> CapturePlan:
    """Place a logic trigger: the edge lands ``trigger_outro`` before ``trace_intro``."""
    if trigger_idle_s is None:
        trigger_intro = LOGIC_TRIGGER_INTRO_MIN
    else:
        if trigger_idle_s < 0:
            raise ValueError(f"trigger_idle_s must not be negative; got {trigger_idle_s}")
        trigger_intro = max(LOGIC_TRIGGER_INTRO_MIN, math.ceil(trigger_idle_s * rate_sa_per_s))
        trigger_intro += trigger_intro % 2
        if trigger_intro > LOGIC_TRIGGER_INTRO_MAX:
            limit_ms = LOGIC_TRIGGER_INTRO_MAX / rate_sa_per_s * 1e3
            raise ConfigurationError(
                f"trigger_idle_s {trigger_idle_s} s exceeds the idle qualifier's range: "
                f"{LOGIC_TRIGGER_INTRO_MAX} samples, {limit_ms:.5g} ms at "
                f"{rate_sa_per_s:.6g} Sa/s. Use a shorter idle or a slower rate"
            )
    trigger_outro = LOGIC_TRIGGER_OUTRO
    edge = min(max(0, int(actual * trigger_position)), actual)
    trace_intro = min(edge + trigger_outro, actual)
    return CapturePlan(
        mode=mode,
        clock_ticks=ticks,
        clock_scale=clock_scale,
        nsamples=actual,
        trace_intro=trace_intro,
        trace_outro=actual - trace_intro,
        trigger_intro=trigger_intro,
        trigger_outro=trigger_outro,
    )


def decode_samples(data: bytes, sample_width: int) -> list[int]:
    """Decode a raw dump into sample counts.

    Parameters
    ----------
    data : bytes
        Bytes as returned by the device.
    sample_width : int
        1 or 2 bytes per sample.

    Returns
    -------
    list of int
        Raw counts. Width-2 samples are **big-endian and signed** on the wire;
        they are shifted into an unsigned range so both widths present the same
        way, with zero at the bottom of scale.
    """
    if sample_width == 1:
        return list(data)
    if sample_width == 2:
        if len(data) % 2:
            raise ValueError(f"odd byte count {len(data)} for 16-bit samples")
        out = []
        for index in range(0, len(data), 2):
            value = int.from_bytes(data[index : index + 2], "big", signed=True)
            out.append(value + 32768)
        return out
    raise ValueError(f"bad sample width: {sample_width}")


def capture(
    vm: VirtualMachine,
    channels: Sequence[str] = ("A",),
    period_s: float = 1e-3,
    nsamples: int = 1000,
    trigger: str | None = None,
    trigger_level: float = 0.5,
    trigger_falling: bool = False,
    trigger_position: float = 0.25,
    timeout_s: float | None = None,
    converter_lo: float | None = None,
    converter_hi: float | None = None,
    awg_running: bool = False,
    analog_filter: bool = True,
) -> CaptureSet:
    """Run one triggered capture and return raw counts.

    Parameters are those of the internal ``_capture_once``, which this forwards
    to; the two signatures are kept identical deliberately, so introspection and
    editor completion see the real arguments rather than a ``**kwargs`` screen.

    Returns
    -------
    CaptureSet
        Raw counts per channel, plus the configuration that produced them.

    Notes
    -----
    **The dual-channel channel-order quirk.** With both analog channels
    enabled the samples interleave in a shared buffer, and the *first* such
    capture after another mode can come back with each channel's samples
    under the other's name. How often depends on the mode and on what ran
    before: MacroChop swapped 5 to 19 entries in 20 with no warm-up, and
    AnalogChop and AnalogFastChop never did (2026-12-20). Re-dumping one
    sample later recovers the right assignment, so it is a phase error, not
    an index error.

    No reset settles it; a **dump** does, not a capture. So on entering
    dual-channel mode this function runs a short **free-running** warm-up ---
    32 + 32 samples, unprescaled, in the planned mode --- dumps two samples of
    it, and discards them: about 52 ms, on the transition only, and 0 swaps in
    410 measured entries. Repeating the caller's own capture, as it once did,
    armed the caller's trigger --- consuming a one-shot event (C-47) --- and
    cost a slow capture's whole length again. Evidence: ARCHITECTURE,
    "Dual-channel capture".

    The reverse transition is unaffected: a single-channel capture following a
    dual one was correct in 30 of 30 trials on each channel.

    See C-13 in ``.claude/journal/`` for how this was found.
    """
    settings = {
        "period_s": period_s,
        "nsamples": nsamples,
        "trigger": trigger,
        "trigger_level": trigger_level,
        "trigger_falling": trigger_falling,
        "trigger_position": trigger_position,
        "timeout_s": timeout_s,
        "converter_lo": converter_lo,
        "converter_hi": converter_hi,
        "awg_running": awg_running,
        "analog_filter": analog_filter,
    }
    requested, _trigger_channel = _requested_channels(channels, trigger)
    settled = vm.last_analog_channels == 2
    # Clear the state before the first write, as capture_mixed does: an
    # interrupted capture may leave the device in another mode, and must not
    # let the next dual capture skip its warm-up.
    vm.last_analog_channels = None
    if len(requested) == 2 and not settled:
        # Settle the channel order, then take the capture that counts.
        _dual_warm_up(vm, channels=channels, **settings)
    result = _capture_once(vm, channels=channels, **settings)
    vm.last_analog_channels = len(requested)
    return result


def _requested_channels(channels: Sequence[str], trigger: str | None) -> tuple[list[str], str]:
    """Validate an analog capture's channels; return them sorted, and the trigger channel."""
    requested = [c.upper() for c in channels]
    if not requested or any(c not in ("A", "B") for c in requested):
        raise ValueError(f"channels must be from 'A', 'B'; got {list(channels)!r}")
    if len(set(requested)) != len(requested):
        raise ValueError(f"duplicate channel in {list(channels)!r}")
    requested.sort()
    trigger_channel = (trigger or requested[0]).upper()
    if trigger_channel not in requested:
        raise ValueError(
            f"trigger channel {trigger_channel!r} is not among captured channels {requested!r}"
        )
    return requested, trigger_channel


#: Samples the channel-order warm-up dumps. Any dump settles the order; the
#: data is discarded (2026-12-20).
WARM_UP_DUMP_SAMPLES = 2


def _warm_up_registers(
    model: DeviceModel, plan: CapturePlan, registers: dict[str, float]
) -> dict[str, float]:
    """Return the registers for the discarded capture that settles channel order.

    The caller's mode, but free-running and short: 32 + 32 samples,
    unprescaled, with the shortest edge filter, ending on a short timeout.
    Each of those replaces something of the caller's that cost a one-shot
    event or the capture itself (C-47; ARCHITECTURE, "Dual-channel capture"):
    - the caller's trigger, armed, consumed the event;
    - the caller's timebase cost a slow capture's whole length, and in mixed
      modes overflowed the timeout counter past ~0.56 s;
    - the caller's idle filter, copied, stretched it by up to ~130 ms;
    - ``TraceIntro`` 0 makes a MacroChop capture take ~177 ms, against ~20 ms.
    """
    short = dataclasses.replace(
        plan,
        clock_scale=1,
        nsamples=64,
        trace_intro=32,
        trace_outro=32,
        trigger_intro=4,
        trigger_outro=4,
    )
    warm = dict(registers)
    warm.update(
        ClockScale=1,
        TraceIntro=32,
        TraceOutro=32,
        TriggerIntro=2,
        TriggerOutro=2,
        SpockOption=0,
        TriggerLogic=0x00,
        TriggerMask=0xFF,
        KitchenSinkA=0,
        Timeout=_timeout_ticks(model, short, 0.001),
    )
    return warm


def _settle_channel_order(vm: VirtualMachine, plan: CapturePlan, registers: dict) -> None:
    """Run the warm-up capture, then dump two samples of it and discard them.

    **It is the dump that settles the channel order, not the capture**
    (2026-12-20): with no dump 20 of 20 mixed entries and 15 of 30 MacroChop
    entries came back swapped; with any dump, none. A whole-record dump cost
    about 150 ms, enough to arm the real capture after a one-shot event had
    passed.
    """
    with vm.transaction(then=b">UD"):
        vm.set_registers(**registers)
    while True:
        code, _timestamp = vm.trace_status()
        if code != TraceStatus.Wait:
            break
    address = vm.read_reply_int()
    address -= address % 2
    width = plan.mode.sample_width
    ring = plan.mode.slot_samples or vm.model().get("capture_buffer_bytes") // width
    with vm.transaction(then=b">"):
        vm.set_registers(
            **_dump_registers(
                plan,
                address=address,
                buffer_width=ring,
                dump_channel=0,
                per_channel=WARM_UP_DUMP_SAMPLES,
            )
        )
    vm.analog_dump_binary()
    vm.read_bytes(WARM_UP_DUMP_SAMPLES * width)


def _dual_warm_up(
    vm: VirtualMachine,
    *,
    channels: Sequence[str],
    period_s: float,
    nsamples: int,
    trigger: str | None,
    trigger_level: float,
    trigger_falling: bool,
    trigger_position: float,
    timeout_s: float | None,
    converter_lo: float | None,
    converter_hi: float | None,
    awg_running: bool,
    analog_filter: bool,
) -> None:
    """Settle the channel order on entering dual-channel analog mode (C-13)."""
    requested, trigger_channel = _requested_channels(channels, trigger)
    model = vm.model()
    plan = plan_capture(
        model,
        period_s=period_s,
        nsamples=nsamples,
        analog_channels=len(requested),
        trigger_position=trigger_position,
    )
    registers = _configure_registers(
        model,
        plan,
        requested=requested,
        trigger_channel=trigger_channel,
        trigger_level=trigger_level,
        trigger_falling=trigger_falling,
        timeout_s=None,  # replaced: the warm-up has its own
        converter_lo=converter_lo,
        converter_hi=converter_hi,
        awg_running=awg_running,
        analog_filter=analog_filter,
    )
    # The caller's timeout is not the warm-up's, so check it here: a request
    # the real capture will refuse must not send anything first.
    _timeout_ticks(model, plan, timeout_s)
    _settle_channel_order(vm, plan, _warm_up_registers(model, plan, registers))


def _configure_registers(
    model: DeviceModel,
    plan: CapturePlan,
    *,
    requested: Sequence[str],
    trigger_channel: str,
    trigger_level: float,
    trigger_falling: bool,
    timeout_s: float | None,
    converter_lo: float | None,
    converter_hi: float | None,
    awg_running: bool,
    analog_filter: bool,
) -> dict[str, float]:
    """Return the register values that configure and arm one capture.

    Pure: no device traffic. Shared by ``_capture_once`` and the test suite's
    scripted-capture builder, so a script cannot drift from what the driver
    sends. The order of the returned mapping is the order the driver stages
    the writes in.

    Parameters
    ----------
    model : DeviceModel
        Device constants; the primary clock sets the timeout in ticks.
    plan : CapturePlan
        The timebase and mode chosen by :func:`plan_capture`.
    requested : sequence of str
        Captured analog channels, upper-case and sorted.
    trigger_channel : str
        ``"A"`` or ``"B"``.
    trigger_level : float
        Comparator threshold as a fraction of full scale, 0 to 1.
    trigger_falling : bool
        Trigger on a falling edge.
    timeout_s : float or None
        Auto-trigger timeout; ``None`` waits indefinitely.
    converter_lo, converter_hi : float or None
        ADC window bounds; ``None`` takes the device's power-on values.
    awg_running : bool
        Keep the waveform generator enabled.
    analog_filter : bool
        Enable the input analog filter.

    Returns
    -------
    dict
        Register names to values, in each register's own units.

    Raises
    ------
    ConfigurationError
        If the timeout exceeds the counter's range.
    """
    if converter_lo is None:
        converter_lo = model.get("converter_lo_power_on", 0.0757598876953125)
    if converter_hi is None:
        converter_hi = model.get("converter_hi_power_on", 0.924224853515625)

    if trigger_channel == "A":
        spock = SpockOption.TriggerTypeHardwareComparator | SpockOption.TriggerSourceA
        trigger_logic = 0x80
        kitchen_a = KitchenSinkA.ChannelAComparatorEnable
    else:
        spock = SpockOption.TriggerTypeHardwareComparator | SpockOption.TriggerSourceB
        trigger_logic = 0x40
        kitchen_a = KitchenSinkA.ChannelBComparatorEnable
    if trigger_falling:
        spock |= SpockOption.TriggerInvert

    analog_enable = sum(1 << (ord(c) - ord("A")) for c in requested)

    kitchen_b = KitchenSinkB.AnalogFilterEnable if analog_filter else 0
    if awg_running:
        kitchen_b |= KitchenSinkB.WaveformGeneratorEnable

    timeout_ticks = _timeout_ticks(model, plan, timeout_s)

    return {
        "TraceMode": plan.mode.trace_mode,
        "BufferMode": plan.mode.buffer_mode,
        "SampleAddress": 0,
        "ClockTicks": plan.clock_ticks,
        "ClockScale": plan.clock_scale,
        "TriggerLevel": trigger_level,
        "TriggerLogic": trigger_logic,
        "TriggerMask": 0xFF ^ trigger_logic,
        "TraceIntro": plan.trace_intro,
        "TraceOutro": plan.trace_outro,
        "TraceDelay": 0,
        "Timeout": timeout_ticks,
        "TriggerIntro": plan.trigger_intro // 2,
        "TriggerOutro": plan.trigger_outro // 2,
        "Prelude": 0,
        "SpockOption": spock,
        "ConverterLo": converter_lo,
        "ConverterHi": converter_hi,
        "KitchenSinkA": kitchen_a,
        "KitchenSinkB": kitchen_b,
        "AnalogEnable": analog_enable,
        "DigitalEnable": 0x00,
    }


def _timeout_ticks(model: DeviceModel, plan: CapturePlan, timeout_s: float | None) -> int:
    """Return the ``Timeout`` register value; 0 waits forever.

    The auto-trigger counter runs at the primary clock divided by 256, and
    must cover the post-trigger capture as well as the requested wait ---
    otherwise it expires while the buffer is still filling.
    """
    if timeout_s is None:
        return 0
    clock_rate = model.get("primary_clock_rate_hz")
    timeout_clock_period = 256 / clock_rate
    tail_samples = plan.trigger_intro + plan.trigger_outro + plan.trace_outro + 2
    tail_s = tail_samples * plan.clock_ticks * plan.clock_scale / clock_rate
    timeout_ticks = math.ceil((tail_s + timeout_s) / timeout_clock_period)
    if timeout_ticks > 0xFFFF:
        longest = 0xFFFF * timeout_clock_period - tail_s
        idle_s = plan.trigger_intro * plan.clock_ticks * plan.clock_scale / clock_rate
        if longest > 0:
            reach = f"the longest supported for this capture is {longest:.4g} s"
        else:
            reach = (
                f"the capture's own tail ({tail_s:.4g} s) already exceeds the "
                f"counter's {0xFFFF * timeout_clock_period:.4g} s, so no finite timeout fits"
            )
        idle = (
            f" The tail includes {idle_s:.4g} s of trigger_idle_s; a shorter idle shortens it."
            if plan.mode.logic_channels and idle_s > 0
            else ""
        )
        raise ConfigurationError(
            f"timeout {timeout_s} s exceeds the counter range; {reach}.{idle} "
            "Use a shorter timeout, timeout_s=None to wait indefinitely, or "
            "trigger_position=0 to shorten the post-trigger tail"
        )
    return timeout_ticks


def _timebase(
    model: DeviceModel, plan: CapturePlan, cause: TraceStatus, channels: int
) -> tuple[float | None, float | None, bool, list[str]]:
    """Return ``(sample_rate, pre_trigger_rate, verified, notes)`` for a capture.

    With two channels each gets half the rate. Shot modes fill the pre-trigger
    buffer at a fixed rate whatever is asked for (JOURNAL C-30), and a shot
    capture that times out never leaves that clock: the whole record is
    uniform at it (JOURNAL C-46).
    """
    clock_rate = model.get("primary_clock_rate_hz")
    clock = model.constants["primary_clock_rate_hz"]
    verified = clock.trusted
    notes = []
    if not verified:
        notes.append(
            f"sample rate derived from a {clock.provenance.value} primary clock rate, "
            "not established on this unit; clock_ticks and clock_scale are exact"
        )
    sample_period = plan.sample_period_s(clock_rate) * channels if clock_rate else None
    pre_period = plan.pre_trigger_sample_period_s(clock_rate) if clock_rate else None
    pre_trigger_rate = 1.0 / (pre_period * channels) if pre_period else None
    if pre_period and cause is TraceStatus.Auto:
        sample_period = pre_period * channels
        pre_trigger_rate = None
    sample_rate = 1.0 / sample_period if sample_period else None
    return sample_rate, pre_trigger_rate, verified, notes


def _dump_registers(
    plan: CapturePlan,
    *,
    address: int,
    buffer_width: int,
    dump_channel: int,
    per_channel: int,
) -> dict[str, float]:
    """Return the register values that program one channel's sample dump.

    Pure, and shared with the test suite's scripted-capture builder for the
    same reason as ``_configure_registers``.

    Parameters
    ----------
    plan : CapturePlan
        The plan the capture ran with.
    address : int
        Buffer address the trace ended at, already aligned for dual capture.
    buffer_width : int
        Capture buffer size in samples of this mode's width.
    dump_channel : int
        Index into the *enabled* channels, not the physical channel.
    per_channel : int
        Samples to dump.

    Returns
    -------
    dict
        Register names to values.
    """
    return {
        "SampleAddress": (address - plan.nsamples) % buffer_width,
        "DumpMode": DumpMode.Native if plan.mode.sample_width == 2 else DumpMode.Raw,
        "DumpChan": dump_channel,
        "DumpCount": per_channel,
        "DumpRepeat": 1,
        "DumpSend": 1,
        "DumpSkip": 0,
    }


def _capture_once(
    vm: VirtualMachine,
    channels: Sequence[str] = ("A",),
    period_s: float = 1e-3,
    nsamples: int = 1000,
    trigger: str | None = None,
    trigger_level: float = 0.5,
    trigger_falling: bool = False,
    trigger_position: float = 0.25,
    timeout_s: float | None = None,
    converter_lo: float | None = None,
    converter_hi: float | None = None,
    awg_running: bool = False,
    analog_filter: bool = True,
) -> CaptureSet:
    """Run exactly one triggered capture and return raw counts.

    Internal. Use :func:`capture`, which additionally works around the
    dual-channel interleave quirk described there.

    Parameters
    ----------
    vm : VirtualMachine
        A connected virtual machine.
    channels : sequence of str
        Analog channels to capture: ``("A",)``, ``("B",)`` or ``("A", "B")``.
        Capturing both halves the samples available to each, because they share
        one buffer.
    period_s : float
        Requested capture window in seconds.
    nsamples : int
        Requested sample count.
    trigger : str, optional
        Channel to trigger on. Defaults to the first captured channel.
    trigger_level : float
        Comparator threshold as a fraction of full scale, 0 to 1.
    trigger_falling : bool
        Trigger on a falling edge instead of a rising one.
    trigger_position : float
        Fraction of the window captured before the trigger.
    timeout_s : float, optional
        Give up waiting for the trigger and capture anyway. ``None`` waits
        indefinitely.
    converter_lo, converter_hi : float, optional
        ADC window bounds. Default to the device's power-on values.
    awg_running : bool
        Keep the waveform generator enabled during the capture. Required when
        capturing the generator's own output in loopback.
    analog_filter : bool
        Enable the input analog filter. On by default, matching upstream.
        Disabling it is useful for establishing what the filter contributes to
        the frequency response.

    Returns
    -------
    CaptureSet
        Raw counts per channel, plus the configuration that produced them.
    """
    requested, trigger_channel = _requested_channels(channels, trigger)

    model = vm.model()
    plan = plan_capture(
        model,
        period_s=period_s,
        nsamples=nsamples,
        analog_channels=len(requested),
        trigger_position=trigger_position,
    )
    if plan.mode.logic_channels:
        # The registers below are analog-only: comparator, converter window,
        # channel trigger bits. With a logic trace mode they would capture
        # garbage while reporting success.
        raise ConfigurationError(
            f"{plan.mode.trace_mode.name} is a logic mode; analog capture cannot "
            "run it. Use capture_logic"
        )

    registers = _configure_registers(
        model,
        plan,
        requested=requested,
        trigger_channel=trigger_channel,
        trigger_level=trigger_level,
        trigger_falling=trigger_falling,
        timeout_s=timeout_s,
        converter_lo=converter_lo,
        converter_hi=converter_hi,
        awg_running=awg_running,
        analog_filter=analog_filter,
    )
    with vm.transaction(then=b">UD"):
        vm.set_registers(**registers)
        # ">UD" rides along in the same exchange: program the staged registers,
        # configure the hardware, arm the trace. Verified against the unbatched
        # path as returning identical data, and each exchange saved is about
        # 16 ms of FTDI latency.

    while True:
        code, _timestamp = vm.trace_status()
        if code != TraceStatus.Wait:
            break
    cause = TraceStatus(code)
    address = vm.read_reply_int()

    buffer_width = model.get("capture_buffer_bytes") // plan.mode.sample_width
    if len(requested) == 2:
        address -= address % 2

    sample_rate, pre_trigger_rate, verified, notes = _timebase(
        model, plan, cause, len(requested)
    )

    # With two channels the buffer is shared, so each gets half the samples and
    # half the effective rate. DumpChan indexes the *enabled* set, not the
    # physical channel, so capturing B alone still dumps from channel 0.
    #
    # The first dual-channel capture after another mode can land on the wrong
    # channel order. The alignment above is not at fault; capture() runs a
    # short dumped warm-up on entry instead. See capture()'s notes.
    per_channel = plan.nsamples // len(requested)
    trigger_index = plan.trigger_sample // len(requested) if cause is TraceStatus.Done else None

    traces: dict[str, Capture] = {}
    for dump_channel, name in enumerate(requested):
        # Only ">" is folded in here. Appending "A" as well returns wrong
        # samples while still reporting success -- the dump must be programmed
        # before it starts.
        with vm.transaction(then=b">"):
            vm.set_registers(
                **_dump_registers(
                    plan,
                    address=address,
                    buffer_width=buffer_width,
                    dump_channel=dump_channel,
                    per_channel=per_channel,
                )
            )
        vm.analog_dump_binary()
        data = vm.read_bytes(per_channel * plan.mode.sample_width)
        traces[name] = Capture(
            samples=decode_samples(data, plan.mode.sample_width),
            cause=cause,
            plan=plan,
            sample_width=plan.mode.sample_width,
            trigger_index=trigger_index,
            clock_ticks=plan.clock_ticks,
            clock_scale=plan.clock_scale,
            sample_rate_sa_per_s=sample_rate,
            sample_rate_is_verified=verified,
            pre_trigger_sample_rate_sa_per_s=pre_trigger_rate,
            notes=list(notes),
            # Analog shot modes change rate at the edge (JOURNAL C-30).
            rate_switch_index=trigger_index if pre_trigger_rate else None,
        )

    return CaptureSet(traces=traces, cause=cause, plan=plan)


# -- logic capture ------------------------------------------------------------

#: The logic inputs in bit order; bit k of a logic sample is ``LOGIC_PINS[k]``.
LOGIC_PINS: tuple[str, ...] = tuple(f"L{k}" for k in range(8))


def _pin_bit(name: str) -> int:
    """Return the bit for a pin name, case-insensitively; ``KeyError`` otherwise."""
    if not isinstance(name, str) or name.upper() not in LOGIC_PINS:
        raise KeyError(f"no logic pin {name!r}; the pins are {', '.join(LOGIC_PINS)}")
    return LOGIC_PINS.index(name.upper())


def _trigger_pattern(
    trigger: str | Mapping[str, int] | None, trigger_falling: bool = False
) -> tuple[int, int] | None:
    """Encode a logic trigger as ``(TriggerLogic, TriggerMask)``.

    ``TriggerMask`` is **active-low**: 0 compares the pin, 1 ignores it ---
    measured 2026-12-18, against the vendor's register table and with its
    worked example. A single pin is shorthand for a one-entry pattern; the
    trigger fires when the pattern *becomes* true.

    Returns
    -------
    tuple of int or None
        ``None`` for free-run (``trigger=None``).
    """
    if trigger is None:
        if trigger_falling:
            raise ValueError(
                "trigger_falling applies to a single-pin trigger; trigger=None free-runs"
            )
        return None
    if isinstance(trigger, str):
        pattern = {trigger: 0 if trigger_falling else 1}
    else:
        if trigger_falling:
            raise ValueError(
                "trigger_falling applies to a single-pin trigger; a pattern already "
                "gives each pin's level"
            )
        pattern = dict(trigger)
        if not pattern:
            raise ValueError("an empty trigger pattern compares nothing and never fires")
    logic = 0
    mask = 0xFF
    seen: dict[int, str] = {}
    for name, level in pattern.items():
        bit = _pin_bit(name)
        if bit in seen:
            raise ValueError(
                f"the pattern names {LOGIC_PINS[bit]} twice: {seen[bit]!r}, {name!r}"
            )
        seen[bit] = name
        if not isinstance(level, int) or level not in (0, 1):
            raise ValueError(f"trigger level for {name} must be 0 or 1; got {level!r}")
        logic |= level << bit
        mask &= ~(1 << bit) & 0xFF
    return logic, mask


def _logic_setup(
    model: DeviceModel,
    *,
    period_s: float,
    nsamples: int,
    trigger: str | Mapping[str, int] | None,
    trigger_falling: bool,
    trigger_position: float,
    trigger_idle_s: float | None,
    timeout_s: float | None,
    awg_running: bool,
) -> tuple[CapturePlan, dict[str, float], tuple[int, int] | None]:
    """Plan a logic capture; return the plan, its registers and the trigger pattern.

    Pure, and shared with the test suite's scripted-capture builder so the two
    cannot drift.
    """
    pattern = _trigger_pattern(trigger, trigger_falling)
    if pattern is None:
        # A trigger comparing no pins never fires (measured 2026-12-19): a
        # free-running capture is a timeout capture.
        if timeout_s is None:
            raise ValueError(
                "trigger=None captures on the timeout, so timeout_s=None would wait "
                "forever; give a timeout_s"
            )
        trigger_position = 0.0
    plan = plan_capture(
        model,
        period_s=period_s,
        nsamples=nsamples,
        analog_channels=0,
        logic=True,
        trigger_position=trigger_position,
        trigger_idle_s=trigger_idle_s,
    )
    registers = _configure_logic_registers(
        model, plan, pattern=pattern, timeout_s=timeout_s, awg_running=awg_running
    )
    return plan, registers, pattern


def _configure_logic_registers(
    model: DeviceModel,
    plan: CapturePlan,
    *,
    pattern: tuple[int, int] | None,
    timeout_s: float | None,
    awg_running: bool,
) -> dict[str, float]:
    """Return the register values that configure a logic capture.

    The analog front end is off. ``DigitalEnable`` made no difference to a
    logic dump on the bench and is written 0xFF to be safe. ``LogicControl``
    and the ``Map`` registers are never written: a pin turned into an output
    could fight whatever is wired to it.
    """
    trigger_logic, trigger_mask = pattern if pattern is not None else (0x00, 0xFF)
    return {
        "TraceMode": plan.mode.trace_mode,
        "BufferMode": plan.mode.buffer_mode,
        "SampleAddress": 0,
        "ClockTicks": plan.clock_ticks,
        "ClockScale": plan.clock_scale,
        "TriggerLogic": trigger_logic,
        "TriggerMask": trigger_mask,
        "TraceIntro": plan.trace_intro,
        "TraceOutro": plan.trace_outro,
        "TraceDelay": 0,
        "Timeout": _timeout_ticks(model, plan, timeout_s),
        # Registers count sample pairs; the planner keeps both even and >= 4.
        "TriggerIntro": plan.trigger_intro // 2,
        "TriggerOutro": plan.trigger_outro // 2,
        "Prelude": 0,
        "SpockOption": 0,
        "KitchenSinkA": 0,
        "KitchenSinkB": KitchenSinkB.WaveformGeneratorEnable if awg_running else 0,
        "AnalogEnable": 0,
        "DigitalEnable": 0xFF,
    }


def capture_logic(
    vm: VirtualMachine,
    period_s: float = 1e-3,
    nsamples: int = 1000,
    trigger: str | Mapping[str, int] | None = None,
    trigger_falling: bool = False,
    trigger_position: float = 0.25,
    trigger_idle_s: float | None = None,
    timeout_s: float | None = 0.1,
    awg_running: bool = False,
) -> Capture:
    """Capture the eight logic inputs and return raw bytes.

    Parameters
    ----------
    vm : VirtualMachine
        A connected virtual machine.
    period_s : float
        Requested capture window in seconds.
    nsamples : int
        Requested sample count.
    trigger : str or mapping or None
        ``"L3"``: an edge on that pin, rising unless ``trigger_falling``.
        ``{"L0": 1, "L2": 0}``: fires when that combination becomes true;
        unnamed pins are ignored. ``None``: free-run, which is a timeout
        capture --- a trigger comparing nothing never fires.
    trigger_falling : bool
        For a single-pin trigger, trigger on its falling edge.
    trigger_position : float
        Fraction of the window before the trigger. Ignored when free-running.
    trigger_idle_s : float, optional
        How long the pattern must have been absent before it counts.
    timeout_s : float, optional
        Capture anyway after this long. Required when free-running.
    awg_running : bool
        Keep the waveform generator enabled during the capture.

    Returns
    -------
    Capture
        One byte per sample in :attr:`Capture.samples`; bit k is Lk.

    Notes
    -----
    Resets ``vm.last_analog_channels``, so the next dual-channel analog
    capture takes its discarded warm-up (JOURNAL C-13): whether a logic
    capture disturbs the interleave phase is unmeasured.
    """
    model = vm.model()
    plan, registers, pattern = _logic_setup(
        model,
        period_s=period_s,
        nsamples=nsamples,
        trigger=trigger,
        trigger_falling=trigger_falling,
        trigger_position=trigger_position,
        trigger_idle_s=trigger_idle_s,
        timeout_s=timeout_s,
        awg_running=awg_running,
    )
    # Before the first write: from here the device may be in a logic mode, and
    # an interrupted capture (Ctrl-C, a link error) must not leave the flag
    # saying the next dual capture can skip its warm-up.
    vm.last_analog_channels = None
    with vm.transaction(then=b">UD"):
        vm.set_registers(**registers)
    while True:
        code, _timestamp = vm.trace_status()
        if code != TraceStatus.Wait:
            break
    completed = time.monotonic()
    cause = TraceStatus(code)
    address = vm.read_reply_int()

    buffer_width = model.get("capture_buffer_bytes") // plan.mode.sample_width
    with vm.transaction(then=b">"):
        vm.set_registers(
            **_dump_registers(
                plan,
                address=address,
                buffer_width=buffer_width,
                dump_channel=0,
                per_channel=plan.nsamples,
            )
        )
    vm.analog_dump_binary()
    data = vm.read_bytes(plan.nsamples)

    sample_rate, pre_trigger_rate, verified, notes = _timebase(model, plan, cause, 1)
    triggered = cause is TraceStatus.Done and pattern is not None
    trigger_index = plan.trigger_sample if triggered else None
    return Capture(
        samples=decode_samples(data, 1),
        cause=cause,
        plan=plan,
        sample_width=1,
        trigger_index=trigger_index,
        clock_ticks=plan.clock_ticks,
        clock_scale=plan.clock_scale,
        sample_rate_sa_per_s=sample_rate,
        sample_rate_is_verified=verified,
        pre_trigger_sample_rate_sa_per_s=pre_trigger_rate if triggered else None,
        notes=list(notes),
        # LogicShot changes rate at trace_intro, after the edge (2026-12-19).
        rate_switch_index=plan.rate_switch_sample if triggered and pre_trigger_rate else None,
        completed_monotonic_s=completed,
    )


# -- mixed analog-and-logic capture -------------------------------------------

#: Logic samples by which the analog record lags the logic record in every
#: mixed mode: analog sample ``j`` of ``n`` channels shows what logic sample
#: ``j * n - 3`` shows. Constant in samples, not seconds, so it is a pipeline
#: offset (measured 2026-12-20; ARCHITECTURE, "Mixed capture, measured").
MIXED_ANALOG_LAG_SAMPLES = 3

#: ``vm.last_analog_channels`` after a two-channel mixed capture. Not an int,
#: so :func:`capture` still takes its dual-channel warm-up after one.
MIXED_TWO_CHANNEL_STATE = "mixed:2"


def _analog_trigger(channel: str, falling: bool) -> dict[str, int]:
    """Return the comparator trigger registers for CHA or CHB."""
    if channel == "A":
        spock = SpockOption.TriggerTypeHardwareComparator | SpockOption.TriggerSourceA
        logic, comparator = 0x80, KitchenSinkA.ChannelAComparatorEnable
    else:
        spock = SpockOption.TriggerTypeHardwareComparator | SpockOption.TriggerSourceB
        logic, comparator = 0x40, KitchenSinkA.ChannelBComparatorEnable
    if falling:
        spock |= SpockOption.TriggerInvert
    return {
        "SpockOption": spock,
        "TriggerLogic": logic,
        "TriggerMask": 0xFF ^ logic,
        "KitchenSinkA": comparator,
    }


def _mixed_setup(
    model: DeviceModel,
    *,
    channels: Sequence[str],
    period_s: float,
    nsamples: int,
    trigger: str | Mapping[str, int] | None,
    trigger_level: float,
    trigger_falling: bool,
    trigger_position: float,
    trigger_idle_s: float | None,
    timeout_s: float | None,
    converter_lo: float | None,
    converter_hi: float | None,
    awg_running: bool,
) -> tuple[CapturePlan, dict[str, float], str]:
    """Plan a mixed capture; return the plan, its registers and the trigger kind.

    The kind is ``"analog"``, ``"logic"`` or ``"none"``. Pure, and shared with
    the test suite's scripted-capture builder so the two cannot drift.
    """
    requested = sorted(c.upper() for c in channels)
    if not requested or any(c not in ("A", "B") for c in requested):
        raise ValueError(f"channels must be from 'A', 'B'; got {list(channels)!r}")
    if len(set(requested)) != len(requested):
        raise ValueError(f"duplicate channel in {list(channels)!r}")

    if isinstance(trigger, str) and trigger.upper() in ("A", "B"):
        kind = "analog"
        channel = trigger.upper()
        if channel not in requested:
            raise ValueError(
                f"trigger channel {channel!r} is not among captured channels {requested!r}"
            )
        if trigger_idle_s is not None:
            raise ValueError(
                "trigger_idle_s applies to logic triggers; an analog trigger has "
                "its own edge filter"
            )
        trigger_registers = _analog_trigger(channel, trigger_falling)
    else:
        pattern = _trigger_pattern(trigger, trigger_falling)
        if pattern is None:
            kind = "none"
            if timeout_s is None:
                raise ValueError(
                    "trigger=None captures on the timeout, so timeout_s=None would "
                    "wait forever; give a timeout_s"
                )
            trigger_position = 0.0
            trigger_registers = {
                "SpockOption": 0,
                "TriggerLogic": 0x00,
                "TriggerMask": 0xFF,
                "KitchenSinkA": 0,
            }
        else:
            kind = "logic"
            logic, mask = pattern
            if ~mask & 0xC0:
                raise ValueError(
                    "L6 and L7 cannot trigger a mixed capture: those trigger bits are "
                    "the analog comparators in mixed modes. Use L0 to L5, or "
                    "capture_logic"
                )
            # Mixed modes compare logic bits only with the comparator trigger
            # type; with "sampled analog" a pattern never fires (2026-12-20).
            trigger_registers = {
                "SpockOption": SpockOption.TriggerTypeHardwareComparator,
                "TriggerLogic": logic,
                "TriggerMask": mask,
                "KitchenSinkA": 0,
            }

    plan = plan_capture(
        model,
        period_s=period_s,
        nsamples=nsamples,
        analog_channels=len(requested),
        logic=True,
        trigger_position=trigger_position,
        trigger_idle_s=trigger_idle_s,
    )
    if converter_lo is None:
        converter_lo = model.get("converter_lo_power_on", 0.0757598876953125)
    if converter_hi is None:
        converter_hi = model.get("converter_hi_power_on", 0.924224853515625)
    kitchen_b = KitchenSinkB.AnalogFilterEnable
    if awg_running:
        kitchen_b |= KitchenSinkB.WaveformGeneratorEnable
    registers = {
        "TraceMode": plan.mode.trace_mode,
        "BufferMode": plan.mode.buffer_mode,
        "SampleAddress": 0,
        "ClockTicks": plan.clock_ticks,
        "ClockScale": plan.clock_scale,
        "TriggerLevel": trigger_level,
        "TriggerLogic": trigger_registers["TriggerLogic"],
        "TriggerMask": trigger_registers["TriggerMask"],
        "TraceIntro": plan.trace_intro,
        "TraceOutro": plan.trace_outro,
        "TraceDelay": 0,
        "Timeout": _timeout_ticks(model, plan, timeout_s),
        "TriggerIntro": plan.trigger_intro // 2,
        "TriggerOutro": plan.trigger_outro // 2,
        "Prelude": 0,
        "SpockOption": trigger_registers["SpockOption"],
        "ConverterLo": converter_lo,
        "ConverterHi": converter_hi,
        "KitchenSinkA": trigger_registers["KitchenSinkA"],
        "KitchenSinkB": kitchen_b,
        "AnalogEnable": sum(1 << (ord(c) - ord("A")) for c in requested),
        "DigitalEnable": 0xFF,
    }
    return plan, registers, kind


def _mixed_warm_up_registers(
    model: DeviceModel, plan: CapturePlan, registers: dict[str, float]
) -> dict[str, float]:
    """Return the mixed entry warm-up's registers: :func:`_warm_up_registers`."""
    return _warm_up_registers(model, plan, registers)


@dataclass(frozen=True)
class MixedCapture:
    """The raw result of one mixed capture.

    Parameters
    ----------
    analog : CaptureSet
        Raw counts per analog channel.
    logic : Capture
        One byte per sample; bit k is Lk.
    cause : TraceStatus
        Why the trace stopped.
    """

    analog: CaptureSet
    logic: Capture
    cause: TraceStatus


def _analog_index(logic_index: int, channels: int, length: int) -> int:
    """Return the analog sample that shows what logic sample ``logic_index`` shows.

    Clamped to the record: an edge in the last logic samples would otherwise
    map one past the end of the analog record.
    """
    index = math.floor((logic_index + MIXED_ANALOG_LAG_SAMPLES) / channels + 0.5)
    return min(index, length - 1)


def capture_mixed(
    vm: VirtualMachine,
    channels: Sequence[str] = ("A", "B"),
    period_s: float = 1e-3,
    nsamples: int = 1000,
    trigger: str | Mapping[str, int] | None = None,
    trigger_level: float = 0.5,
    trigger_falling: bool = False,
    trigger_position: float = 0.25,
    trigger_idle_s: float | None = None,
    timeout_s: float | None = 0.1,
    converter_lo: float | None = None,
    converter_hi: float | None = None,
    awg_running: bool = False,
) -> MixedCapture:
    """Capture analog channels and the eight logic inputs together; return raw data.

    Parameters
    ----------
    vm : VirtualMachine
        A connected virtual machine.
    channels : sequence of str
        Analog channels: ``("A",)``, ``("B",)`` or ``("A", "B")``.
    period_s : float
        Requested capture window in seconds.
    nsamples : int
        Requested logic samples; each analog channel gets
        ``nsamples / len(channels)``. At most 6144.
    trigger : str or mapping or None
        ``"A"`` or ``"B"``: an edge on that analog channel through
        ``trigger_level``. ``"L3"`` or ``{"L0": 1, "L2": 0}``: a logic edge or
        pattern, as :func:`capture_logic`, on L0 to L5 only --- in mixed modes
        the L6 and L7 trigger bits are the analog comparators. ``None``:
        free-run, a timeout capture.
    trigger_level : float
        Analog trigger threshold as a fraction of the converter window.
    trigger_falling : bool
        Trigger on a falling edge (analog, or a single logic pin).
    trigger_position : float
        Fraction of the window before the trigger. Ignored when free-running.
    trigger_idle_s : float, optional
        Logic triggers only: how long the pattern must have been absent.
    timeout_s : float, optional
        Capture anyway after this long. Required when free-running.
    converter_lo, converter_hi : float, optional
        ADC window bounds. Default to the device's power-on values.
    awg_running : bool
        Keep the waveform generator enabled during the capture.

    Returns
    -------
    MixedCapture
        Raw analog counts per channel and logic bytes.

    Notes
    -----
    **Warm-up.** The first two-channel mixed capture after any other mode
    often comes back with CHA and CHB swapped, and every later one was right
    (66 of 66, 2026-12-20): C-13's quirk, more often. This function discards
    one capture on entering two-channel mixed mode, as :func:`capture` does
    on entering dual-channel analog --- but free-running, on a short timeout,
    so it can neither wait for the trigger nor consume a one-shot event.
    Afterwards ``vm.last_analog_channels`` holds
    :data:`MIXED_TWO_CHANNEL_STATE`, so the next dual analog capture takes
    its own warm-up.

    **Alignment.** The analog record lags the logic record by
    :data:`MIXED_ANALOG_LAG_SAMPLES` logic samples. The analog captures'
    ``trigger_index`` and ``rate_switch_index`` already account for it;
    :meth:`bitscope.scope.Scope.capture_mixed` builds the shared time axis.
    """
    model = vm.model()
    plan, registers, kind = _mixed_setup(
        model,
        channels=channels,
        period_s=period_s,
        nsamples=nsamples,
        trigger=trigger,
        trigger_level=trigger_level,
        trigger_falling=trigger_falling,
        trigger_position=trigger_position,
        trigger_idle_s=trigger_idle_s,
        timeout_s=timeout_s,
        converter_lo=converter_lo,
        converter_hi=converter_hi,
        awg_running=awg_running,
    )
    requested = sorted(c.upper() for c in channels)
    entering = len(requested) == 2 and vm.last_analog_channels != MIXED_TWO_CHANNEL_STATE
    # Before the first write, as capture_logic: an interrupted capture must
    # not leave a state that lets the next capture skip its warm-up.
    vm.last_analog_channels = None
    if entering:
        _settle_channel_order(vm, plan, _mixed_warm_up_registers(model, plan, registers))
    result = _mixed_once(vm, model, plan, registers, kind, requested)
    vm.last_analog_channels = MIXED_TWO_CHANNEL_STATE if len(requested) == 2 else None
    return result


def _mixed_once(
    vm: VirtualMachine,
    model: DeviceModel,
    plan: CapturePlan,
    registers: dict[str, float],
    kind: str,
    requested: list[str],
) -> MixedCapture:
    """Run exactly one mixed capture with the registers given."""
    with vm.transaction(then=b">UD"):
        vm.set_registers(**registers)
    while True:
        code, _timestamp = vm.trace_status()
        if code != TraceStatus.Wait:
            break
    completed = time.monotonic()
    cause = TraceStatus(code)
    address = vm.read_reply_int()
    n_analog = len(requested)
    if n_analog == 2:
        address -= address % 2
    ring = plan.mode.slot_samples

    def dump(dump_channel: int, count: int) -> list[int]:
        with vm.transaction(then=b">"):
            vm.set_registers(
                **_dump_registers(
                    plan,
                    address=address,
                    buffer_width=ring,
                    dump_channel=dump_channel,
                    per_channel=count,
                )
            )
        vm.analog_dump_binary()
        return decode_samples(vm.read_bytes(count), 1)

    triggered = cause is TraceStatus.Done and kind != "none"
    per_channel = plan.nsamples // n_analog

    analog_rate, analog_pre, verified, notes = _timebase(model, plan, cause, n_analog)
    traces: dict[str, Capture] = {}
    for dump_channel, name in enumerate(requested):
        traces[name] = Capture(
            samples=dump(dump_channel, per_channel),
            cause=cause,
            plan=plan,
            sample_width=1,
            trigger_index=(
                _analog_index(plan.trigger_sample, n_analog, per_channel) if triggered else None
            ),
            clock_ticks=plan.clock_ticks,
            clock_scale=plan.clock_scale,
            sample_rate_sa_per_s=analog_rate,
            sample_rate_is_verified=verified,
            pre_trigger_sample_rate_sa_per_s=analog_pre if triggered else None,
            notes=list(notes),
            rate_switch_index=(
                _analog_index(plan.rate_switch_sample, n_analog, per_channel)
                if triggered and analog_pre
                else None
            ),
            completed_monotonic_s=completed,
        )

    logic_rate, logic_pre, verified, notes = _timebase(model, plan, cause, 1)
    logic = Capture(
        samples=dump(128, plan.nsamples),
        cause=cause,
        plan=plan,
        sample_width=1,
        trigger_index=plan.trigger_sample if triggered else None,
        clock_ticks=plan.clock_ticks,
        clock_scale=plan.clock_scale,
        sample_rate_sa_per_s=logic_rate,
        sample_rate_is_verified=verified,
        pre_trigger_sample_rate_sa_per_s=logic_pre if triggered else None,
        notes=list(notes),
        rate_switch_index=plan.rate_switch_sample if triggered and logic_pre else None,
        completed_monotonic_s=completed,
    )
    return MixedCapture(
        analog=CaptureSet(traces=traces, cause=cause, plan=plan), logic=logic, cause=cause
    )
