"""The built-in waveform generator.

Built in Phase 3 only as far as producing a known signal for loopback testing;
it is not a user-facing feature until v1.1 (D-0009).

This is the first part of the driver that makes the device **drive a pin**.
Every register it touches was deliberately excluded from the Phase 2 writability
survey for that reason, so enabling the generator is done explicitly rather than
as a side effect of something else.

The frequency-solving approach and the register sequence are derived from
``jonathanhogg/scopething`` (BSD 2-Clause); see ``THIRD_PARTY_NOTICES.md``.

.. warning::

   The generator's output frequency is derived from the same primary clock as
   the sampler. Capturing it in loopback therefore **cannot** verify the sample
   rate: the measured samples-per-cycle is exactly the programmed ratio however
   wrong the absolute clock rate is. Settling that needs a frequency reference
   external to the device.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from enum import IntEnum
from typing import TYPE_CHECKING

from bitscope.capture import KitchenSinkB
from bitscope.errors import BitScopeError

if TYPE_CHECKING:
    from bitscope.vm import VirtualMachine


class WaveformError(BitScopeError):
    """No generator configuration satisfies the requested frequency."""


class Waveform(IntEnum):
    """Built-in wavetable shapes."""

    SINE = 0
    TRIANGLE = 1
    EXPONENTIAL = 2
    SQUARE = 3


@dataclass(frozen=True)
class WaveformPlan:
    """A resolved generator configuration.

    Parameters
    ----------
    clock : int
        Generator clock divider.
    size : int
        Output buffer length in samples.
    nwaves : int
        Whole cycles held in that buffer.
    actual_frequency_hz : float
        Frequency the device will produce, which may differ slightly from the
        request. Inherits the uncertainty of the primary clock rate.
    """

    clock: int
    size: int
    nwaves: int
    actual_frequency_hz: float


def plan_waveform(
    frequency_hz: float,
    primary_clock_rate_hz: float,
    wavetable_size: int = 1024,
    sample_buffer_size: int = 1024,
    minimum_clock: int = 33,
    min_samples: int = 50,
    max_error: float = 1e-4,
) -> WaveformPlan:
    """Solve for a generator configuration producing ``frequency_hz``.

    The device emits whole cycles from a fixed-size buffer clocked by an integer
    divider, so only certain frequencies are exactly representable. This
    searches dividers for an exact solution and otherwise returns the closest
    within ``max_error``.

    Parameters
    ----------
    frequency_hz : float
        Requested output frequency.
    primary_clock_rate_hz : float
        Device primary clock.
    wavetable_size, sample_buffer_size, minimum_clock : int
        Device constants.
    min_samples : int
        Minimum samples per cycle, which bounds the divider.
    max_error : float
        Largest acceptable fractional frequency error.

    Returns
    -------
    WaveformPlan

    Raises
    ------
    WaveformError
        If nothing within ``max_error`` exists.
    """
    max_clock = min(0xFFFF, math.floor(primary_clock_rate_hz / frequency_hz / min_samples))
    min_clock = max(
        minimum_clock,
        math.ceil(primary_clock_rate_hz / frequency_hz / sample_buffer_size),
    )
    if min_clock > max_clock:
        raise WaveformError(
            f"{frequency_hz} Hz needs a clock divider in [{min_clock}, {max_clock}], "
            "which is empty; try a different frequency or min_samples"
        )

    best: tuple[float, WaveformPlan] | None = None
    for clock in range(min_clock, max_clock + 1):
        width = primary_clock_rate_hz / frequency_hz / clock
        nwaves = int(sample_buffer_size / width)
        if nwaves < 1:
            continue
        size = round(nwaves * width)
        if size < 1:
            continue
        actual = primary_clock_rate_hz * nwaves / size / clock
        plan = WaveformPlan(clock=clock, size=size, nwaves=nwaves, actual_frequency_hz=actual)
        if actual == frequency_hz:
            return plan
        error = abs(frequency_hz - actual) / frequency_hz
        if error < max_error and (best is None or error < best[0]):
            best = (error, plan)

    if best is None:
        raise WaveformError(
            f"no configuration within {max_error:g} relative error of {frequency_hz} Hz"
        )
    return best[1]


def start_waveform(
    vm: VirtualMachine,
    frequency_hz: float,
    waveform: Waveform | Sequence[float] = Waveform.SINE,
    low_v: float = 0.0,
    high_v: float | None = None,
    duty: float = 0.5,
    min_samples: int = 50,
) -> WaveformPlan:
    """Start the waveform generator.

    Parameters
    ----------
    vm : VirtualMachine
        A connected virtual machine.
    frequency_hz : float
        Requested output frequency.
    waveform : Waveform or sequence of float
        A built-in shape, or an explicit wavetable of exactly
        ``awg_wavetable_size`` values in [0, 1) describing **one period**. A
        custom table is how superimposed tones are produced: the table holds one
        period of their greatest common divisor, and each tone appears as a
        whole number of cycles within it.
    low_v, high_v : float
        Output range in volts. ``high_v`` defaults to the device maximum.
    duty : float
        Duty ratio for shapes that use one.
    min_samples : int
        Minimum samples per output cycle. This sets the frequency ceiling:
        roughly ``primary_clock / awg_minimum_clock / min_samples``, or about
        24 kHz at the default of 50. Lower it to reach higher frequencies at the
        cost of a coarser reconstructed waveform.

    Returns
    -------
    WaveformPlan
        The configuration applied, including the frequency actually produced.
    """
    model = vm.model()
    awg_max = model.get("logic_high_v", 3.3)
    if high_v is None:
        high_v = awg_max
    if not 0 <= low_v <= high_v <= awg_max:
        raise ValueError(f"require 0 <= low_v <= high_v <= {awg_max}, got {low_v}..{high_v}")

    plan = plan_waveform(
        frequency_hz,
        primary_clock_rate_hz=model.get("primary_clock_rate_hz"),
        wavetable_size=model.get("awg_wavetable_size", 1024),
        sample_buffer_size=model.get("awg_sample_buffer_size", 1024),
        minimum_clock=model.get("awg_minimum_clock", 33),
        min_samples=min_samples,
    )

    # 1. Put one period of the shape into the wavetable, either by asking the
    #    device to synthesise a built-in or by writing an explicit table.
    table_size = model.get("awg_wavetable_size", 1024)
    if isinstance(waveform, Waveform):
        with vm.transaction():
            vm.set_registers(Cmd=0, Mode=int(waveform), Ratio=duty)
        vm.synthesize_wavetable()
    else:
        values = list(waveform)
        if len(values) != table_size:
            raise ValueError(
                f"a custom wavetable needs exactly {table_size} values, got {len(values)}"
            )
        with vm.transaction():
            vm.set_registers(Cmd=0, Mode=1, Address=0, Size=1)
        vm.wavetable_write(bytes(min(max(0, round(value * 256)), 255) for value in values))

    # 2. Scale and offset it into the output buffer.
    offset_v = (high_v + low_v) / 2 - awg_max / 2
    with vm.transaction():
        vm.set_registers(
            Cmd=0,
            Mode=0,
            Level=(high_v - low_v) / awg_max,
            Offset=offset_v / awg_max,
            Ratio=plan.nwaves * model.get("awg_wavetable_size", 1024) / plan.size,
            Index=0,
            Address=0,
            Size=plan.size,
        )
    vm.translate_wavetable()

    # 3. Clock the buffer out.
    with vm.transaction():
        vm.set_registers(
            Cmd=2,
            Mode=0,
            Clock=plan.clock,
            Modulo=plan.size,
            Mark=10,
            Space=1,
            Rest=0x7F00,
            Option=0x8004,
        )
    vm.control_clock_generator()

    # 4. Enable the output. This is the point at which a pin starts driving.
    with vm.transaction():
        vm.set_registers(KitchenSinkB=KitchenSinkB.WaveformGeneratorEnable)
    vm.configure_device_hardware()

    return plan


def stop_waveform(vm: VirtualMachine) -> None:
    """Stop the waveform generator and stop driving the output pin.

    Undoes both halves of :func:`start_waveform`, in reverse. Halting the
    **clock generator** is the part that matters: clearing
    ``KitchenSinkB.WaveformGeneratorEnable`` alone leaves the buffer still
    being clocked out to the pin, and the output continues at full amplitude.

    Measured on a BS10U, 2026-09-13: after ``KitchenSinkB = 0`` and ``U``, the
    output stayed at 3.298 V peak-to-peak, unchanged. ``Cmd = 2`` with ``Z``
    runs the clock generator and every other command vector tried (0, 1, 3, 4,
    5) halts it; ``Cmd = 0`` is used here for symmetry with the staging writes
    in :func:`start_waveform`. See C-17 in ``.claude/journal/``.
    """
    # Halt the clock generator first, so the pin stops being driven at once.
    with vm.transaction():
        vm.set_registers(Cmd=0, Mode=0)
    vm.control_clock_generator()
    with vm.transaction():
        vm.set_registers(KitchenSinkB=0)
    vm.configure_device_hardware()


def intended_samples(
    plan: WaveformPlan,
    waveform: Waveform,
    n: int,
    sample_period_s: float,
    low_v: float,
    high_v: float,
    phase: float = 0.0,
) -> list[float]:
    """Reconstruct the waveform the generator was asked to produce.

    Evaluates the ideal shape at the capture's sample instants, in volts, for
    comparison against what was measured.

    Parameters
    ----------
    plan : WaveformPlan
        The configuration in use; supplies the actual output frequency.
    waveform : Waveform
        Shape.
    n : int
        Number of samples to produce.
    sample_period_s : float
        Seconds between captured samples.
    low_v, high_v : float
        Output range in volts.
    phase : float
        Phase offset in cycles, 0 to 1.

    Returns
    -------
    list of float
        Ideal values in volts.
    """
    amplitude = (high_v - low_v) / 2
    midpoint = (high_v + low_v) / 2
    out = []
    for index in range(n):
        turns = plan.actual_frequency_hz * index * sample_period_s + phase
        fraction = turns % 1.0
        if waveform is Waveform.SINE:
            shape = math.sin(2 * math.pi * fraction)
        elif waveform is Waveform.TRIANGLE:
            shape = 4 * abs(fraction - 0.5) - 1
        elif waveform is Waveform.SQUARE:
            shape = 1.0 if fraction < 0.5 else -1.0
        elif waveform is Waveform.EXPONENTIAL:
            shape = 2 * math.exp(-3 * fraction) - 1
        else:
            raise ValueError(f"unhandled waveform {waveform!r}")
        out.append(midpoint + amplitude * shape)
    return out


# -- wavetable builders ---------------------------------------------------
#
# The device synthesises sine, triangle, exponential and square itself. Anything
# else -- a sawtooth, a sum of tones, an arbitrary shape -- has to be written as
# an explicit table. These build one period, normalised into [0, 1), ready to
# hand to :func:`start_waveform`.


def sine_table(size: int = 1024) -> list[float]:
    """One period of a sine, in [0, 1).

    Parameters
    ----------
    size : int
        Number of table entries.

    Returns
    -------
    list of float
        Values in [0, 1), starting at mid-scale and rising.
    """
    return [0.5 + 0.5 * math.sin(2 * math.pi * i / size) for i in range(size)]


def triangle_table(size: int = 1024, symmetry: float = 0.5) -> list[float]:
    """One period of a triangle wave.

    Parameters
    ----------
    size : int
        Number of table entries.
    symmetry : float
        Fraction of the period spent rising. ``0.5`` is a symmetric triangle;
        values approaching 0 or 1 approach a sawtooth.

    Returns
    -------
    list of float
        Values in [0, 1), starting at 0.
    """
    if not 0.0 < symmetry < 1.0:
        raise ValueError(f"symmetry must be in (0, 1), got {symmetry}")
    out = []
    for i in range(size):
        phase = i / size
        if phase < symmetry:
            out.append(phase / symmetry)
        else:
            out.append((1.0 - phase) / (1.0 - symmetry))
    return out


def sawtooth_table(size: int = 1024, rising: bool = True) -> list[float]:
    """One period of a sawtooth ramp.

    The device has no built-in sawtooth, so this is written as an explicit
    table. Unlike a triangle, a sawtooth contains **all** harmonics rather than
    only odd ones, which makes it a useful shape for exercising a signal chain.

    Parameters
    ----------
    size : int
        Number of table entries.
    rising : bool
        ``True`` for a rising ramp, ``False`` for a falling one.

    Returns
    -------
    list of float
        Values in [0, 1).
    """
    ramp = [i / size for i in range(size)]
    return ramp if rising else [1.0 - value for value in ramp]


def square_table(size: int = 1024, duty: float = 0.5) -> list[float]:
    """One period of a square wave.

    Parameters
    ----------
    size : int
        Number of table entries.
    duty : float
        Fraction of the period spent high, in (0, 1).

    Returns
    -------
    list of float
        Values of 0.0 or 1.0 only.
    """
    if not 0.0 < duty < 1.0:
        raise ValueError(f"duty must be in (0, 1), got {duty}")
    return [1.0 if i / size < duty else 0.0 for i in range(size)]


def tone_sum_table(frequencies, size: int = 1024, headroom: float = 0.95):
    """One period of several superimposed tones.

    The table must hold a whole number of cycles of every tone, so the period is
    the greatest common divisor of the frequencies. That divisor is also the
    frequency the generator must be driven at.

    Parameters
    ----------
    frequencies : sequence of float
        Tone frequencies in hertz. Rounded to integers to take a divisor.
    size : int
        Number of table entries.
    headroom : float
        Peak amplitude as a fraction of full scale, leaving room for overshoot.

    Returns
    -------
    tuple
        ``(fundamental_hz, table)``. Drive the generator at ``fundamental_hz``.

    Examples
    --------
    >>> fundamental, table = tone_sum_table([1000, 1500])
    >>> fundamental
    500
    """
    values = [round(f) for f in frequencies]
    if not values or any(v <= 0 for v in values):
        raise ValueError(f"frequencies must be positive, got {list(frequencies)!r}")
    fundamental = values[0]
    for value in values[1:]:
        fundamental = math.gcd(fundamental, value)
    summed = []
    for i in range(size):
        phase = i / size
        summed.append(sum(math.sin(2 * math.pi * (v / fundamental) * phase) for v in values))
    peak = max(abs(value) for value in summed) or 1.0
    return fundamental, [0.5 + 0.5 * headroom * value / peak for value in summed]
