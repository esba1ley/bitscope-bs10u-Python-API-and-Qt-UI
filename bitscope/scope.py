"""The instrument-level API.

Everything below this module speaks in registers, counts and device modes. This
one speaks in **volts and seconds**, and is what you should normally use::

    from bitscope import Scope

    with Scope.discover() as scope:
        trace = scope.capture(duration_s=4e-3, volts=(-1, 4.5))["A"]
        print(trace.volts[:10], trace.seconds[:10])

With more than one BitScope attached, ``Scope(serial=...)`` chooses one;
:meth:`Scope.discover` refuses to guess.

Honesty about accuracy
----------------------
Calibration is **per unit**: the constants come from the attached unit's entry
in a units file, keyed by its USB serial (:mod:`bitscope.units`), and
:class:`Trace` says whether its axes are referred to a reference outside the
instrument rather than letting a caller assume:

``volts_are_absolute``
    True when the unit's converter scale, offset and bottom limit and this
    channel's gain and offset are all trusted --- measured or derived on this
    unit. Unit 1's scale is
    anchored to an external regulated rail.
``seconds_are_absolute``
    True when the unit's primary clock rate is trusted. Unit 1's was measured
    against a reference transferred from the host's NTP-disciplined clock.

A unit with no entry is usable on typical constants and reports both flags
``False``. Read either flag as "referred to an outside reference", **never** as
"accurate": unit 1's volts axis inherits the rail's own ~2 % tolerance and its
seconds axis about +/- 25 ppm, and one channel may report ``False`` while the
other reports ``True``. See ``.claude/ARCHITECTURE.md``.
"""

from __future__ import annotations

import dataclasses
import time
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, ClassVar

import numpy as np

from bitscope.calibrate import (
    ChannelCorrection,
    ConverterCalibration,
    calibration_for,
    corrections_for,
)
from bitscope.capture import (
    LOGIC_PINS,
    MIXED_ANALOG_LAG_SAMPLES,
    TraceStatus,
    _pin_bit,
    capture,
    capture_logic,
    capture_mixed,
)
from bitscope.errors import BitScopeError
from bitscope.generator import Waveform, start_waveform, stop_waveform
from bitscope.transport import SerialLink, Transport
from bitscope.vm import VirtualMachine

if TYPE_CHECKING:
    from collections.abc import Iterator, Mapping, Sequence

    from bitscope.generator import WaveformPlan
    from bitscope.models import DeviceModel


class NoDeviceError(BitScopeError):
    """No BitScope could be found."""


class AmbiguousDeviceError(NoDeviceError):
    """More than one BitScope is attached and nothing said which to open.

    A subclass of :class:`NoDeviceError`, so existing handlers still catch it:
    from the caller's side, the device it meant could not be determined.
    """


def time_axis(
    samples: int,
    trigger_index: int | None,
    sample_rate_hz: float,
    pre_trigger_sample_rate_hz: float | None = None,
    rate_switch_index: int | None = None,
) -> np.ndarray:
    """Build a trace's time axis, zeroed at the trigger.

    Separated out because this is where the subtle arithmetic lives, and it is
    testable with no instrument.

    Parameters
    ----------
    samples : int
        Number of samples in the record.
    trigger_index : int or None
        Index of the triggering edge. ``None`` --- an untriggered capture ---
        zeroes the axis at the first sample instead, there being no trigger to
        refer to.
    sample_rate_hz : float
        Rate the post-trigger samples were acquired at.
    pre_trigger_sample_rate_hz : float, optional
        Rate the pre-trigger samples were acquired at, when it differs. Shot
        modes fill their pre-trigger buffer at a fixed rate whatever rate is
        asked for, so a uniform axis places every pre-trigger sample at the
        wrong time --- a quarter of the record at the default trigger position.
        See ARCHITECTURE, "Shot modes sample the pre-trigger region at a fixed
        rate", and JOURNAL C-30.
    rate_switch_index : int, optional
        Index where the rate changes from the pre-trigger rate, when that is
        not the trigger. LogicShot switches ``trigger_outro`` samples after
        the edge (measured 2026-12-19); analog shot modes switch at the edge,
        which is the default.

    Returns
    -------
    numpy.ndarray
        Seconds, negative before the trigger.
    """
    return _axis_at(
        np.arange(samples, dtype=float),
        trigger_index,
        sample_rate_hz,
        pre_trigger_sample_rate_hz,
        rate_switch_index,
    )


def _axis_at(
    index: np.ndarray,
    trigger_index: int | None,
    sample_rate_hz: float,
    pre_trigger_sample_rate_hz: float | None,
    rate_switch_index: int | None,
) -> np.ndarray:
    """Evaluate :func:`time_axis` at arbitrary, possibly fractional, positions.

    A mixed capture's analog samples sit between logic samples, at positions
    ``j * channels - 3`` of the logic record; this places them on its axis.
    """
    origin = trigger_index if trigger_index is not None else 0
    if pre_trigger_sample_rate_hz is None:
        return (index - origin) / sample_rate_hz
    switch = origin if rate_switch_index is None else rate_switch_index
    # Before the switch, samples are at the pre-trigger rate; after it, at the
    # requested one. Zero stays at the trigger, wherever the switch falls.
    return (np.minimum(index, switch) - origin) / pre_trigger_sample_rate_hz + np.maximum(
        index - switch, 0
    ) / sample_rate_hz


def _longer_run(
    data: np.ndarray, switch: int, pre_rate_hz: float, post_rate_hz: float
) -> tuple[np.ndarray, float]:
    """Return whichever side of a rate switch is longer, with its rate.

    Ties go to the post-switch side, the one sampled at the requested rate.
    """
    if switch > len(data) - switch:
        return data[:switch], pre_rate_hz
    return data[switch:], post_rate_hz


@dataclass(frozen=True)
class Trace:
    """One channel's captured waveform, in volts and seconds.

    Parameters
    ----------
    channel : str
        ``"A"`` or ``"B"``.
    volts : numpy.ndarray
        Samples converted through the converter calibration.
    seconds : numpy.ndarray
        Time axis with zero at the trigger point, so pre-trigger samples are
        negative.
    counts : numpy.ndarray
        The raw device counts the volts were derived from.
    sample_rate_hz : float
        Samples per second.
    trigger_index : int or None
        Index of the trigger point, or ``None`` if the trace did not trigger.
    cause : TraceStatus
        Why the trace stopped.
    window_v : tuple of float
        The input window this capture used.
    volts_are_absolute, seconds_are_absolute : bool
        Whether each axis is traceable to a reference. See the module docstring.
    pre_trigger_sample_rate_hz : float or None
        Rate the pre-trigger samples were acquired at, when it differs from
        :attr:`sample_rate_hz`. ``None`` means the record is uniformly sampled.
        Only shot modes set it; see :meth:`uniform_span`.
    rate_switch_index : int or None
        Where the rate changes, when that is not :attr:`trigger_index`. Analog
        shot modes switch at the edge, so only a mixed shot capture sets it.
    """

    channel: str
    volts: np.ndarray
    seconds: np.ndarray
    counts: np.ndarray
    sample_rate_hz: float
    trigger_index: int | None
    cause: TraceStatus
    window_v: tuple[float, float]
    volts_are_absolute: bool = False
    seconds_are_absolute: bool = False
    pre_trigger_sample_rate_hz: float | None = None
    rate_switch_index: int | None = None

    @property
    def uniformly_sampled(self) -> bool:
        """Whether one sample rate describes the whole record."""
        return self.pre_trigger_sample_rate_hz is None

    def uniform_span(self) -> tuple[np.ndarray, float]:
        """Return the longest evenly sampled run, with its rate.

        An FFT, a PSD or any frequency estimate assumes evenly spaced samples.
        A shot-mode record is not evenly spaced: its pre-trigger region is
        acquired at a fixed rate whatever rate was asked for. Each side of the
        trigger *is* even on its own, so this returns the longer side at its
        own rate --- usually the post-trigger part, the pre-trigger part when
        the trigger sits late in the record.

        Returns the whole record for a uniformly sampled trace, so callers need
        no special case.

        Returns
        -------
        tuple
            ``(volts, rate_hz)``.
        """
        if self.uniformly_sampled or self.trigger_index is None:
            return self.volts, self.sample_rate_hz
        switch = (
            self.trigger_index if self.rate_switch_index is None else self.rate_switch_index
        )
        return _longer_run(
            self.volts, switch, self.pre_trigger_sample_rate_hz, self.sample_rate_hz
        )

    def __len__(self) -> int:
        """Return the number of samples."""
        return len(self.volts)

    @property
    def duration_s(self) -> float:
        """Length of the capture in seconds."""
        return float(self.seconds[-1] - self.seconds[0]) if len(self.seconds) > 1 else 0.0

    @property
    def peak_to_peak_v(self) -> float:
        """Difference between the largest and smallest sample."""
        return float(self.volts.max() - self.volts.min())

    @property
    def mean_v(self) -> float:
        """Arithmetic mean of the samples."""
        return float(self.volts.mean())

    @property
    def rms_v(self) -> float:
        """Root-mean-square about zero, not about the mean."""
        return float(np.sqrt(np.mean(self.volts**2)))

    @property
    def triggered(self) -> bool:
        """Whether the trace stopped on a trigger rather than a timeout."""
        return self.cause is TraceStatus.Done

    def clipped(self, margin: float = 0.01) -> bool:
        """Whether the signal reached the edges of the selected window.

        Parameters
        ----------
        margin : float
            Fraction of the window treated as the edge.
        """
        bottom, top = self.window_v
        edge = (top - bottom) * margin
        return bool(self.volts.min() <= bottom + edge or self.volts.max() >= top - edge)


@dataclass(frozen=True)
class TraceSet:
    """Traces captured together, keyed by channel.

    Parameters
    ----------
    traces : dict of str to Trace
        Per-channel results.
    cause : TraceStatus
        Why the trace stopped. Shared by every channel.
    """

    traces: dict[str, Trace] = field(default_factory=dict)
    cause: TraceStatus = TraceStatus.Done

    def __getitem__(self, channel: str) -> Trace:
        """Return one channel's trace.

        Raises
        ------
        KeyError
            If that channel was not part of the capture, naming what was.
        """
        name = channel.upper()
        if name not in self.traces:
            raise KeyError(
                f"channel {channel!r} was not captured; this set has "
                f"{self.channels}. Pass channels={(name,)} to capture()."
            )
        return self.traces[name]

    def __iter__(self) -> Iterator[str]:
        """Iterate channel names."""
        return iter(self.traces)

    def __len__(self) -> int:
        """Return the number of channels captured."""
        return len(self.traces)

    @property
    def channels(self) -> list[str]:
        """Channel names present, sorted."""
        return sorted(self.traces)


@dataclass(frozen=True)
class LogicTrace:
    """The eight logic inputs, captured together, with a time axis.

    Parameters
    ----------
    samples : numpy.ndarray
        One ``uint8`` per sample; bit k is input Lk.
    seconds : numpy.ndarray
        Time axis with zero at the triggering edge.
    sample_rate_hz : float
        Samples per second after the rate switch; the whole record's rate if
        uniformly sampled.
    trigger_index : int or None
        Index of the triggering edge; ``None`` if the capture did not trigger,
        or was free-running.
    cause : TraceStatus
        Why the device ended the trace. A free-running capture ends ``Auto``.
    pre_trigger_sample_rate_hz : float or None
        Rate before :attr:`rate_switch_index`, for a triggered LogicShot
        capture; ``None`` when uniformly sampled.
    rate_switch_index : int or None
        Where the rate changes. LogicShot switches ``trigger_outro`` samples
        after the edge, so it is not :attr:`trigger_index` (measured
        2026-12-19).
    seconds_are_absolute : bool
        Whether the time axis is traceable to a reference.
    completed_monotonic_s : float or None
        Host ``time.monotonic()`` when the device reported the trace complete.
    unavailable_pins : tuple of str
        Inputs whose bits do not hold that pin's level. A mixed capture with an
        analog trigger records the analog comparators in bits 6 and 7, so L6
        and L7 are listed (measured 2026-12-20); :meth:`pin` refuses them.
    """

    samples: np.ndarray
    seconds: np.ndarray
    sample_rate_hz: float
    trigger_index: int | None
    cause: TraceStatus
    pre_trigger_sample_rate_hz: float | None = None
    rate_switch_index: int | None = None
    seconds_are_absolute: bool = False
    completed_monotonic_s: float | None = None
    unavailable_pins: tuple[str, ...] = ()

    #: The input names, in bit order.
    pins: ClassVar[tuple[str, ...]] = LOGIC_PINS

    def pin(self, name: str) -> np.ndarray:
        """Return one input's levels, 0 or 1, as ``uint8``.

        Raises
        ------
        KeyError
            If ``name`` is not ``L0`` to ``L7`` (case-insensitive).
        ValueError
            If that input was not captured; see :attr:`unavailable_pins`.
        """
        bit = _pin_bit(name)
        if LOGIC_PINS[bit] in self.unavailable_pins:
            raise ValueError(
                f"{LOGIC_PINS[bit]} was not captured: with an analog trigger, a mixed "
                "capture records the analog comparator outputs in place of L6 and L7. "
                "Trigger on a logic pin, or free-run, to capture them"
            )
        return (self.samples >> bit) & 1

    @property
    def triggered(self) -> bool:
        """Whether a trigger fired; never true for a free-running capture."""
        return self.trigger_index is not None

    @property
    def uniformly_sampled(self) -> bool:
        """Whether one sample rate describes the whole record."""
        return self.pre_trigger_sample_rate_hz is None

    def uniform_span(self) -> tuple[np.ndarray, float]:
        """Return the longest evenly sampled run, with its rate.

        For a triggered LogicShot capture that is the longer of the parts
        before and after :attr:`rate_switch_index`, at its own rate; otherwise
        the whole record.

        Returns
        -------
        tuple
            ``(samples, rate_hz)``.
        """
        if self.uniformly_sampled or self.rate_switch_index is None:
            return self.samples, self.sample_rate_hz
        return _longer_run(
            self.samples,
            self.rate_switch_index,
            self.pre_trigger_sample_rate_hz,
            self.sample_rate_hz,
        )

    def __len__(self) -> int:
        """Return the number of samples."""
        return len(self.samples)


@dataclass(frozen=True)
class MixedTrace:
    """Analog channels and the eight logic inputs, captured together.

    Each part is the type its own capture returns, so the meters, spectrum,
    :func:`~bitscope.uart.decode_uart` and :func:`~bitscope.vcd.write_vcd`
    work on it unchanged. The parts share one time axis: zero at the trigger,
    or at the logic record's first sample if there was none. Their sample
    counts and rates differ.

    Parameters
    ----------
    analog : TraceSet
        The analog channels, in volts.
    logic : LogicTrace
        L0 to L7.
    cause : TraceStatus
        Why the trace stopped.
    """

    analog: TraceSet
    logic: LogicTrace
    cause: TraceStatus


class Scope:
    """A connected BitScope, addressed in volts and seconds.

    Parameters
    ----------
    port : str, optional
        Device node. Omit to discover one.
    serial : str, optional
        USB serial of the unit to open, chosen among the discovered BitScopes.
        Cannot be combined with ``port`` or ``vm``, which already say which
        unit is meant.
    vm : VirtualMachine, optional
        An already-built virtual machine to drive instead of opening a port.
        Chiefly for testing against a fake transport, but also the escape hatch
        if you need to configure the link yourself.

    Raises
    ------
    ValueError
        If ``serial`` is given together with ``port`` or ``vm``. Either the
        serial would be silently ignored or it would contradict them.
    NoDeviceError
        If no port is given, no ``vm`` is supplied, and none can be found; or if
        ``serial`` names a unit that is not attached, naming those that are.
    AmbiguousDeviceError
        If more than one BitScope is attached and neither ``port`` nor
        ``serial`` says which. The driver refuses to guess: the units differ in
        their calibration, and the first one listed is an accident of USB
        enumeration.
    """

    def __init__(
        self,
        port: str | None = None,
        *,
        serial: str | None = None,
        vm: VirtualMachine | None = None,
    ):
        if serial is not None and (port is not None or vm is not None):
            given = "port" if port is not None else "vm"
            raise ValueError(
                f"serial={serial!r} cannot be combined with {given}=; "
                "pass one way of choosing the unit"
            )
        if vm is not None:
            self.port = port or "<injected>"
            self._vm = vm
        else:
            if port is None:
                port = self._choose_port(serial)
            self.port = port
            self._vm = VirtualMachine(Transport(SerialLink(port)))
        try:
            if vm is None:
                self._vm.reset()
            self._model = self._vm.model()
            self._calibration = calibration_for(self._model)
            self._corrections = corrections_for(self._model)
        except BaseException:
            # A link this constructor opened has no other owner: no Scope
            # exists to close it, so a units-file error would leak the port
            # (and hold it against the next open). An injected vm belongs to
            # the caller, who closes it.
            if vm is None:
                self._vm.close()
            raise
        self._generator_running = False

    @staticmethod
    def _choose_port(serial: str | None) -> str:
        """Pick the device node to open among the discovered BitScopes."""
        found = SerialLink.ports()
        if serial is not None:
            for info in found:
                if info.serial_number == serial:
                    return info.device
            seen = ", ".join(info.serial_number or "no serial" for info in found)
            raise NoDeviceError(
                f"no BitScope with serial {serial!r} found; "
                + (f"found {seen}" if found else "no BitScope is attached at all")
            )
        if not found:
            raise NoDeviceError(
                "no BitScope found. Check it is plugged in and appears as /dev/cu.usbserial-*"
            )
        if len(found) > 1:
            listed = ", ".join(
                f"{info.device} ({info.serial_number or 'no serial'})" for info in found
            )
            raise AmbiguousDeviceError(
                f"{len(found)} BitScopes found: {listed}. Pass serial= or port= to choose one"
            )
        return found[0].device

    @classmethod
    def discover(cls) -> Scope:
        """Open the one attached BitScope.

        Returns
        -------
        Scope

        Raises
        ------
        NoDeviceError
            If no BitScope is attached.
        AmbiguousDeviceError
            If more than one is attached. Construct :class:`Scope` with
            ``serial=`` or a port to choose one.
        """
        return cls()

    # -- lifecycle ---------------------------------------------------------

    def close(self) -> None:
        """Stop the generator if running and close the link."""
        try:
            if self._generator_running:
                self.stop_generator()
        finally:
            self._vm.close()

    def __enter__(self) -> Scope:
        """Enter a context that closes the instrument on exit."""
        return self

    def __exit__(self, *exc_info: object) -> None:
        """Close the instrument."""
        self.close()

    def __repr__(self) -> str:
        """Describe the connected instrument.

        ``<Scope BS001003 · <serial> (unit 1) on /dev/cu.usbserial-<serial>>``
        for a labelled unit. Without a label the serial stands alone, and
        without a serial the unit is ``unidentified``.
        """
        serial = self.serial
        label = self._model.label
        if serial is None:
            unit = self.unit_label
        elif label:
            unit = f"{serial} ({label})"
        else:
            unit = serial
        return f"<Scope {self._model.revision} \u00b7 {unit} on {self.port}>"

    # -- what is attached --------------------------------------------------

    @property
    def model(self) -> DeviceModel:
        """Constants for the attached device, each with its provenance."""
        return self._model

    @property
    def serial(self) -> str | None:
        """USB serial of the attached unit, or ``None`` if the link reports none."""
        return self._model.serial

    @property
    def unit_label(self) -> str:
        """The attached unit's units-file label, else its serial.

        ``"unidentified"`` when neither is known.
        """
        return self._model.label or self._model.serial or "unidentified"

    @property
    def calibration(self) -> ConverterCalibration:
        """The converter calibration in use."""
        return self._calibration

    def correction(self, channel: str) -> ChannelCorrection:
        """Return one channel's correction.

        Parameters
        ----------
        channel : str
            ``"A"`` or ``"B"``, case-insensitive.

        Returns
        -------
        ~bitscope.calibrate.ChannelCorrection

        Raises
        ------
        KeyError
            If that channel does not exist, naming what does.
        """
        name = channel.upper()
        if name not in self._corrections:
            raise KeyError(
                f"no channel {channel!r}; this device has {sorted(self._corrections)}"
            )
        return self._corrections[name]

    @property
    def volts_are_absolute(self) -> bool:
        """Whether *every* channel's volts are referred to an outside reference.

        Deliberately conservative: one uncalibrated channel makes this False,
        because it is what a device-level readout such as an axis label should
        say. Per-channel truth is on each :class:`Trace`.
        """
        return self._calibration.is_absolute and all(
            correction.is_absolute for correction in self._corrections.values()
        )

    @property
    def seconds_are_absolute(self) -> bool:
        """Whether the time axis is referred to an outside reference.

        True when this unit's primary clock rate is trusted --- measured or
        derived for this unit, not a revision's typical value.
        """
        return self._model.constants["primary_clock_rate_hz"].trusted

    @property
    def revision(self) -> str:
        """The revision string the device reports."""
        return self._model.revision

    @property
    def widest_window_v(self) -> tuple[float, float]:
        """The largest input window selectable on *every* channel.

        The intersection rather than the union: each channel maps the shared
        converter window to slightly different input volts, and a bound offered
        to a caller has to be achievable on all of them.
        """
        cal = self._calibration
        bottom, top = cal.window(cal.lo_min, cal.hi_max)
        lows = [c.apply([bottom])[0] for c in self._corrections.values()]
        highs = [c.apply([top])[0] for c in self._corrections.values()]
        return max(lows), min(highs)

    # -- capture -----------------------------------------------------------

    def capture(
        self,
        channels: Sequence[str] = ("A",),
        duration_s: float = 1e-3,
        samples: int = 1000,
        volts: tuple[float, float] | None = None,
        trigger: str | None = None,
        trigger_level_v: float | None = None,
        trigger_falling: bool = False,
        trigger_position: float = 0.25,
        timeout_s: float | None = 0.1,
    ) -> TraceSet:
        """Capture a waveform and return it in volts and seconds.

        Parameters
        ----------
        channels : sequence of str
            Analog channels: ``("A",)``, ``("B",)`` or ``("A", "B")``. Capturing
            both halves the samples and the rate available to each.
        duration_s : float
            Capture window in seconds.
        samples : int
            Requested sample count; the device may return fewer.
        volts : tuple of float, optional
            Input window as ``(low, high)``. Defaults to the widest available,
            which cannot clip but resolves most coarsely.
        trigger : str, optional
            Channel to trigger on. Defaults to the first captured channel.
        trigger_level_v : float, optional
            Threshold in volts. Defaults to the middle of the window.
        trigger_falling : bool
            Trigger on a falling edge rather than a rising one.
        trigger_position : float
            Fraction of the window captured before the trigger.
        timeout_s : float, optional
            Capture anyway after this long without a trigger. ``None`` waits
            indefinitely.

        Returns
        -------
        TraceSet
            Traces keyed by channel.

        Raises
        ------
        KeyError
            If a named channel --- captured or triggering --- does not exist on
            this device, naming the ones that do.
        ValueError
            If no channel is named, if one is named twice, or if the trigger
            channel exists but is not among those captured.
        """
        converter_lo, converter_hi, bottom, top = self._window(channels, volts)
        trigger_channel = (trigger or channels[0]).upper()
        level = self._trigger_register_level(trigger_channel, trigger_level_v, bottom, top)

        captured = capture(
            self._vm,
            channels=channels,
            period_s=duration_s,
            nsamples=samples,
            trigger=trigger,
            trigger_level=level,
            trigger_falling=trigger_falling,
            trigger_position=trigger_position,
            timeout_s=timeout_s,
            converter_lo=converter_lo,
            converter_hi=converter_hi,
            awg_running=self._generator_running,
        )

        traces = {}
        for name in captured.channels:
            raw = captured[name]
            seconds = time_axis(
                len(raw.samples),
                raw.trigger_index,
                raw.sample_rate_sa_per_s,
                raw.pre_trigger_sample_rate_sa_per_s,
            )
            traces[name] = self._trace(name, raw, seconds, converter_lo, converter_hi)
        return TraceSet(traces=traces, cause=captured.cause)

    def _window(
        self, channels: Sequence[str], volts: tuple[float, float] | None
    ) -> tuple[float, float, float, float]:
        """Return ``(converter_lo, converter_hi, bottom, top)`` for a capture.

        ``bottom``/``top`` are the achieved window in converter volts.
        """
        cal = self._calibration
        low_v, high_v = self.widest_window_v if volts is None else volts
        # volts= is in *input* volts and ConverterLo/Hi are in *converter*
        # volts, and the channels map between them differently. Take the union
        # over the captured channels so none of them clips; selecting for one
        # would quietly clip the other. See D-0022.
        names = [name.upper() for name in channels]
        # These per-channel lookups run before anything reaches the capture
        # layer, so they, not its own checks, are what a bad channel name
        # meets first. Going through correction() makes that a named error
        # rather than a bare KeyError from a dict; the empty case has to be
        # caught here too, since min() over no channels says nothing useful.
        if not names:
            raise ValueError(f"at least one channel must be captured; got {list(channels)!r}")
        lows = [self.correction(name).unapply(low_v) for name in names]
        highs = [self.correction(name).unapply(high_v) for name in names]
        converter_lo, converter_hi = cal.settings_for(min(lows), max(highs))
        bottom, top = cal.window(converter_lo, converter_hi)
        return converter_lo, converter_hi, bottom, top

    def _trigger_register_level(
        self, channel: str, level_v: float | None, bottom: float, top: float
    ) -> float:
        """Return ``TriggerLevel`` for a threshold in input volts on ``channel``."""
        cal = self._calibration
        if level_v is None:
            # bottom/top are the *achieved* converter-volts window -- pinned
            # at the clamp if the request wasn't reachable, per settings_for's
            # documented pinning behaviour -- not the requested low_v/high_v.
            # Mapping it through the trigger channel's own correction keeps
            # the default inside the achieved window, so it can never clamp
            # at the register floor/ceiling below; the requested window can,
            # on a pinning request. See JOURNAL C-26.
            level_v = sum(self.correction(channel).apply([bottom, top])) / 2
        # The comparator takes a fraction of the converter's *full* range --
        # the same affine map ConverterLo/ConverterHi pass through -- not a
        # fraction of the selected window. Normalising against the window made
        # the trigger fire at the wrong voltage and, near the window's edges,
        # never fire at all: the capture fell back to its timeout in silence.
        # See JOURNAL C-26. TriggerLevel is U0.16, so the result must be in
        # [0, 1); a level the converter cannot reach clamps rather than wraps.
        # The comparator taps the signal after the channel's front end, so a
        # level named in input volts travels back through that channel's
        # correction before becoming a register value. The trigger names one
        # channel, so there is nothing ambiguous here. See D-0022.
        level = cal.volts_to_register(self.correction(channel).unapply(level_v))
        return min(max(level, 0.0), 1.0)

    def _trace(
        self, name: str, raw, seconds: np.ndarray, converter_lo: float, converter_hi: float
    ) -> Trace:
        """Convert one channel's raw capture to a :class:`Trace`."""
        cal = self._calibration
        counts = np.asarray(raw.samples, dtype=np.int64)
        # full_scale must come from the capture: the fast modes return one
        # byte per sample, so it is 255 rather than 65535 (JOURNAL C-27).
        correction = self.correction(name)
        # The shared converter gives converter volts; the channel's own
        # front end turns those into input volts. See D-0022.
        values = np.asarray(
            correction.apply(
                cal.counts_to_volts(
                    counts, converter_lo, converter_hi, full_scale=raw.full_scale
                )
            ),
            dtype=float,
        )
        bottom, top = cal.window(converter_lo, converter_hi)
        return Trace(
            channel=name,
            volts=values,
            seconds=seconds,
            counts=counts,
            sample_rate_hz=raw.sample_rate_sa_per_s,
            pre_trigger_sample_rate_hz=raw.pre_trigger_sample_rate_sa_per_s,
            trigger_index=raw.trigger_index,
            cause=raw.cause,
            window_v=tuple(correction.apply([bottom, top])),
            volts_are_absolute=cal.is_absolute and correction.is_absolute,
            seconds_are_absolute=self.seconds_are_absolute,
        )

    def capture_mixed(
        self,
        channels: Sequence[str] = ("A", "B"),
        duration_s: float = 1e-3,
        samples: int = 1000,
        volts: tuple[float, float] | None = None,
        trigger: str | Mapping[str, int] | None = None,
        trigger_level_v: float | None = None,
        trigger_falling: bool = False,
        trigger_position: float = 0.25,
        trigger_idle_s: float | None = None,
        timeout_s: float | None = 0.1,
    ) -> MixedTrace:
        """Capture analog channels and the eight logic inputs on one time axis.

        Parameters
        ----------
        channels : sequence of str
            Analog channels: ``("A",)``, ``("B",)`` or ``("A", "B")``.
        duration_s : float
            Capture window in seconds.
        samples : int
            Logic samples, at most 6144. As with :meth:`capture`, two analog
            channels share them: each gets ``samples / len(channels)``.
        volts : tuple of float, optional
            Analog input window as ``(low, high)``; the widest by default.
        trigger : str or mapping or None
            ``"A"`` or ``"B"``: an analog edge through ``trigger_level_v``.
            ``"L3"`` or ``{"L0": 1, "L2": 0}``: a logic edge or pattern on L0
            to L5, as :meth:`capture_logic` --- L6 and L7 cannot trigger a mixed
            capture. ``None`` free-runs: unlike :meth:`capture`, whose default
            triggers on the first channel, there is no obvious default here.
        trigger_level_v : float, optional
            Analog threshold in volts; the middle of the window by default.
        trigger_falling : bool
            Trigger on a falling edge.
        trigger_position : float
            Fraction of the window before the trigger.
        trigger_idle_s : float, optional
            Logic triggers only: how long the pattern must have been absent.
        timeout_s : float, optional
            Capture anyway after this long. Required when free-running.

        Returns
        -------
        MixedTrace
            The analog traces and the logic trace, on one time axis.

        Raises
        ------
        KeyError
            If an analog channel does not exist on this device, or a logic pin
            is not L0 to L7.
        ValueError
            For a trigger on L6 or L7, an analog trigger with
            ``trigger_idle_s``, a trigger channel not captured, or free-running
            with no timeout.

        Notes
        -----
        **With an analog trigger, L6 and L7 are not captured.** The device
        records the analog comparators' outputs in their bits instead, so
        :attr:`LogicTrace.unavailable_pins` lists them and
        :meth:`LogicTrace.pin` refuses them. A logic trigger, or free-running,
        captures all eight.
        """
        converter_lo, converter_hi, bottom, top = self._window(channels, volts)
        level = 0.5
        analog_trigger = isinstance(trigger, str) and trigger.upper() in ("A", "B")
        if analog_trigger:
            level = self._trigger_register_level(trigger.upper(), trigger_level_v, bottom, top)
        raw = capture_mixed(
            self._vm,
            channels=channels,
            period_s=duration_s,
            nsamples=samples,
            trigger=trigger,
            trigger_level=level,
            trigger_falling=trigger_falling,
            trigger_position=trigger_position,
            trigger_idle_s=trigger_idle_s,
            timeout_s=timeout_s,
            converter_lo=converter_lo,
            converter_hi=converter_hi,
            awg_running=self._generator_running,
        )
        raw_logic = raw.logic
        data = np.asarray(raw_logic.samples, dtype=np.uint8)
        axis = (
            raw_logic.trigger_index,
            raw_logic.sample_rate_sa_per_s,
            raw_logic.pre_trigger_sample_rate_sa_per_s,
            raw_logic.rate_switch_index,
        )
        logic = LogicTrace(
            samples=data,
            seconds=time_axis(len(data), *axis),
            sample_rate_hz=raw_logic.sample_rate_sa_per_s,
            trigger_index=raw_logic.trigger_index,
            cause=raw_logic.cause,
            pre_trigger_sample_rate_hz=raw_logic.pre_trigger_sample_rate_sa_per_s,
            rate_switch_index=raw_logic.rate_switch_index,
            seconds_are_absolute=self.seconds_are_absolute,
            completed_monotonic_s=raw_logic.completed_monotonic_s,
            # An analog trigger turns bits 6 and 7 into the comparators.
            unavailable_pins=("L6", "L7") if analog_trigger else (),
        )
        n_analog = len(raw.analog)
        traces = {}
        for name in raw.analog.channels:
            channel = raw.analog[name]
            # Analog sample j shows what logic sample j * n - 3 shows
            # (MIXED_ANALOG_LAG_SAMPLES): evaluate the logic axis there.
            positions = np.arange(len(channel.samples)) * n_analog - MIXED_ANALOG_LAG_SAMPLES
            seconds = _axis_at(positions.astype(float), *axis)
            trace = self._trace(name, channel, seconds, converter_lo, converter_hi)
            traces[name] = dataclasses.replace(
                trace, rate_switch_index=channel.rate_switch_index
            )
        return MixedTrace(
            analog=TraceSet(traces=traces, cause=raw.cause), logic=logic, cause=raw.cause
        )

    # -- generator ---------------------------------------------------------

    def capture_logic(
        self,
        duration_s: float = 1e-3,
        samples: int = 1000,
        trigger: str | Mapping[str, int] | None = None,
        trigger_falling: bool = False,
        trigger_position: float = 0.25,
        trigger_idle_s: float | None = None,
        timeout_s: float | None = 0.1,
    ) -> LogicTrace:
        """Capture the eight logic inputs, L0 to L7.

        Parameters
        ----------
        duration_s : float
            Capture window in seconds.
        samples : int
            Requested sample count; the device may return fewer.
        trigger : str or mapping or None
            ``"L3"``: an edge on that pin, rising unless ``trigger_falling``.
            ``{"L0": 1, "L2": 0}``: fires when that combination becomes true;
            unnamed pins are ignored. ``None``: free-run, which captures on
            the timeout --- above 10 MSa/s a free-running capture runs at
            10 MSa/s, LogicShot's pre-trigger rate.
        trigger_falling : bool
            For a single-pin trigger, trigger on its falling edge.
        trigger_position : float
            Fraction of the window before the trigger. Ignored when
            free-running.
        trigger_idle_s : float, optional
            How long the pattern must have been absent before it counts, from
            4 samples to 131,070 samples at the chosen rate. Defaults to 4
            samples.
        timeout_s : float, optional
            Capture anyway after this long. ``None`` waits indefinitely, and
            is refused when free-running.

        Returns
        -------
        LogicTrace
            The samples, a time axis zeroed at the triggering edge, and how
            the capture ended.

        Raises
        ------
        KeyError
            If a trigger names a pin other than ``L0`` to ``L7``.
        ValueError
            If the trigger or its arguments are inconsistent.
        """
        raw = capture_logic(
            self._vm,
            period_s=duration_s,
            nsamples=samples,
            trigger=trigger,
            trigger_falling=trigger_falling,
            trigger_position=trigger_position,
            trigger_idle_s=trigger_idle_s,
            timeout_s=timeout_s,
            awg_running=self._generator_running,
        )
        data = np.asarray(raw.samples, dtype=np.uint8)
        return LogicTrace(
            samples=data,
            seconds=time_axis(
                len(data),
                raw.trigger_index,
                raw.sample_rate_sa_per_s,
                raw.pre_trigger_sample_rate_sa_per_s,
                raw.rate_switch_index,
            ),
            sample_rate_hz=raw.sample_rate_sa_per_s,
            trigger_index=raw.trigger_index,
            cause=raw.cause,
            pre_trigger_sample_rate_hz=raw.pre_trigger_sample_rate_sa_per_s,
            rate_switch_index=raw.rate_switch_index,
            seconds_are_absolute=self.seconds_are_absolute,
            completed_monotonic_s=raw.completed_monotonic_s,
        )

    def capture_logic_repeatedly(
        self,
        *,
        holdoff_s: float = 0.0,
        count: int | None = None,
        **capture_logic_arguments,
    ) -> Iterator[LogicTrace]:
        """Capture logic again and again, holding off after each trigger.

        A bench oscilloscope's hold-off: no trigger is accepted within
        ``holdoff_s`` of the previous one. It is enforced on the host, by not
        re-arming the device until the window has passed, so anything in the
        window is missed. Contrast ``trigger_idle_s``, which the device
        applies within one capture.

        Parameters
        ----------
        holdoff_s : float
            Minimum time from one trigger to the next. The previous trigger's
            time is estimated on the host as when the device reported the
            trace complete, less the record after the edge. That report
            arrives up to one USB latency period (16 ms) late, so the hold-off
            can run up to about 16 ms long, never short. Anything below the
            time a re-arm takes (about 50 ms) is already met.
        count : int, optional
            Captures to take; ``None`` runs until the caller stops iterating.
        **capture_logic_arguments
            Passed to :meth:`capture_logic` on every capture.

        Returns
        -------
        iterator of LogicTrace
            One trace per capture, triggered or not. Only a triggered capture
            starts a hold-off window.

        Raises
        ------
        ValueError
            If ``holdoff_s`` is negative, or given without a trigger: a
            free-running capture has no trigger to hold off from.
        """
        if holdoff_s < 0:
            raise ValueError(f"holdoff_s must not be negative; got {holdoff_s}")
        if holdoff_s and capture_logic_arguments.get("trigger") is None:
            raise ValueError(
                "holdoff_s needs a trigger: a free-running capture has no trigger to "
                "hold off from"
            )
        return self._repeat_logic(holdoff_s, count, capture_logic_arguments)

    def _repeat_logic(
        self, holdoff_s: float, count: int | None, arguments: dict
    ) -> Iterator[LogicTrace]:
        """Yield logic captures; the generator behind :meth:`capture_logic_repeatedly`."""
        last_trigger = None
        taken = 0
        while count is None or taken < count:
            if last_trigger is not None and holdoff_s:
                wait = last_trigger + holdoff_s - time.monotonic()
                if wait > 0:
                    time.sleep(wait)
            trace = self.capture_logic(**arguments)
            if trace.triggered:
                # seconds is zero at the edge, so its last value is the record
                # after the trigger. Count from the status reply, not from the
                # end of the dump, which comes several exchanges later.
                completed = trace.completed_monotonic_s
                if completed is None:
                    completed = time.monotonic()
                last_trigger = completed - float(trace.seconds[-1])
            taken += 1
            yield trace

    def generate(
        self,
        frequency_hz: float,
        waveform: Waveform | Sequence[float] = Waveform.SINE,
        low_v: float = 0.0,
        high_v: float | None = None,
        min_samples: int = 50,
    ) -> WaveformPlan:
        """Start the built-in waveform generator.

        The output is unipolar, 0 to +3.3 V, and cannot swing below ground.

        Parameters
        ----------
        frequency_hz : float
            Requested frequency. The device may produce a nearby one; the plan
            returned says which.
        waveform : Waveform or sequence of float
            A built-in shape, or an explicit 1024-point wavetable.
        low_v, high_v : float
            Output range in volts.
        min_samples : int
            Minimum samples per cycle, which sets the frequency ceiling.

        Returns
        -------
        WaveformPlan
        """
        plan = start_waveform(
            self._vm,
            frequency_hz,
            waveform,
            low_v=low_v,
            high_v=high_v,
            min_samples=min_samples,
        )
        self._generator_running = True
        return plan

    def stop_generator(self) -> None:
        """Stop the generator and stop driving the output pin."""
        stop_waveform(self._vm)
        self._generator_running = False

    @property
    def generator_running(self) -> bool:
        """Whether the generator is currently driving its pin."""
        return self._generator_running

    # -- escape hatch ------------------------------------------------------

    @property
    def vm(self) -> VirtualMachine:
        """The underlying virtual machine, for register-level access."""
        return self._vm
