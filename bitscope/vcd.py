"""Export logic captures as Value Change Dump (VCD) files.

VCD (IEEE 1364 §18) is the plain-text format PulseView and ``sigrok-cli``
read, so any protocol sigrok decodes is reachable from a capture without
bringing sigrok's GPL code into this package: they run as separate programs
(D-0028). UART is also decoded natively, by :mod:`bitscope.uart`.

VCD records times, not sample numbers, so LogicShot's two-rate time axis
needs no special case. Times are integers in a declared unit, chosen as the
largest legal unit no larger than half the shortest sample period. At half a
period, rounding cannot merge two samples onto one timestamp, which a whole
period can: a 0.99993 us sample period on a 1 us unit collides within about
7000 samples.

Example
-------
::

    trace = scope.capture_logic(trigger="L4", trigger_falling=True)
    write_vcd(trace, "burst.vcd", names={"L4": "uno_tx"})
"""

from __future__ import annotations

import datetime
import os
from typing import TYPE_CHECKING

import numpy as np

from bitscope.capture import LOGIC_PINS, _pin_bit

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from typing import TextIO

    from bitscope.scope import LogicTrace

#: Legal VCD time units as (multiplier, unit, seconds), largest first.
UNITS: tuple[tuple[int, str, float], ...] = tuple(
    (multiplier, unit, multiplier * scale)
    for unit, scale in (
        ("s", 1.0),
        ("ms", 1e-3),
        ("us", 1e-6),
        ("ns", 1e-9),
        ("ps", 1e-12),
        ("fs", 1e-15),
    )
    for multiplier in (100, 10, 1)
    if multiplier * scale <= 1.0
)


def timescale_for(trace: LogicTrace) -> tuple[int, str, float]:
    """Return ``(multiplier, unit, seconds)`` for a trace's VCD timescale.

    The largest legal unit no larger than half the shortest interval between
    samples, so no two samples can round onto one timestamp.
    """
    seconds = np.asarray(trace.seconds, dtype=float)
    one_sample = 1.0 / trace.sample_rate_hz
    shortest = float(np.diff(seconds).min()) if len(seconds) > 1 else one_sample
    for multiplier, unit, size in UNITS:
        if size <= shortest / 2:
            return multiplier, unit, size
    return UNITS[-1]


def _signals(
    pins: Sequence[str] | None, names: Mapping[str, str] | None
) -> list[tuple[str, str]]:
    """Return ``(pin, name)`` per exported signal, validated."""
    chosen = [LOGIC_PINS[_pin_bit(p)] for p in (pins if pins is not None else LOGIC_PINS)]
    if len(set(chosen)) != len(chosen):
        raise ValueError(f"a pin is exported twice: {list(pins)}")
    renames = {LOGIC_PINS[_pin_bit(p)]: name for p, name in (names or {}).items()}
    stray = set(renames) - set(chosen)
    if stray:
        raise ValueError(f"names given for pins not exported: {sorted(stray)}")
    signals = [(pin, renames.get(pin, pin)) for pin in chosen]
    for _pin, name in signals:
        if not name or any(c.isspace() for c in name):
            raise ValueError(
                f"a VCD signal name must be non-empty with no spaces; got {name!r}"
            )
    labels = [name for _pin, name in signals]
    if len(set(labels)) != len(labels):
        raise ValueError(f"signal names must be unique; got {labels}")
    return signals


def to_vcd(
    trace: LogicTrace,
    pins: Sequence[str] | None = None,
    names: Mapping[str, str] | None = None,
    date: str | None = None,
) -> str:
    """Return a logic trace as VCD text.

    Parameters
    ----------
    trace : bitscope.scope.LogicTrace
        The capture to export.
    pins : sequence of str, optional
        Which inputs to export, in order; every captured input by default
        (all eight, unless :attr:`~bitscope.scope.LogicTrace.unavailable_pins`
        lists some).
    names : mapping, optional
        Signal names for pins, e.g. ``{"L4": "uno_tx"}``; others keep their pin
        names. Names must be non-empty, without spaces, and unique.
    date : str, optional
        The ``$date`` text; the current UTC time by default. Fix it for
        reproducible output.

    Returns
    -------
    str
        The VCD file's contents. Times are shifted so the first sample is at
        0; the trigger's time is in the header comment.

    Raises
    ------
    KeyError
        If a pin is not ``L0`` to ``L7``.
    ValueError
        If a pin is exported twice or was not captured, or a name is invalid or
        repeated.
    """
    from bitscope import __version__

    if pins is None:
        # A pin the capture did not record is left out rather than exported
        # as whatever its bit held.
        pins = [p for p in LOGIC_PINS if p not in trace.unavailable_pins]
    else:
        for pin in pins:
            trace.pin(pin)  # raises for a pin that was not captured
    signals = _signals(pins, names)
    multiplier, unit, unit_s = timescale_for(trace)
    seconds = np.asarray(trace.seconds, dtype=float)
    ticks = np.round((seconds - seconds[0]) / unit_s).astype(np.int64)
    levels = np.stack([trace.pin(pin) for pin, _name in signals], axis=1)
    ids = [chr(33 + k) for k in range(len(signals))]

    notes = [
        f"bitscope logic capture of {len(seconds)} samples at {trace.sample_rate_hz:g} Sa/s"
    ]
    if trace.pre_trigger_sample_rate_hz is not None:
        notes.append(
            f"pre-trigger rate {trace.pre_trigger_sample_rate_hz:g} Sa/s, "
            f"rate switch at sample {trace.rate_switch_index}"
        )
    notes.append(f"cause {trace.cause.name}")
    if trace.trigger_index is None:
        notes.append("no trigger")
    else:
        notes.append(
            f"trigger at {int(ticks[trace.trigger_index])} ({multiplier} {unit} units)"
        )
    notes.append("times shifted so the first sample is at 0")

    if date is None:
        date = datetime.datetime.now(datetime.UTC).isoformat(timespec="seconds")
    lines = [
        f"$date {date} $end",
        f"$version bitscope {__version__} $end",
        f"$comment {'; '.join(notes)} $end",
        f"$timescale {multiplier} {unit} $end",
        "$scope module bitscope $end",
        *(
            f"$var wire 1 {ident} {name} $end"
            for ident, (_p, name) in zip(ids, signals, strict=True)
        ),
        "$upscope $end",
        "$enddefinitions $end",
        "#0",
        "$dumpvars",
        *(f"{int(levels[0, k])}{ident}" for k, ident in enumerate(ids)),
        "$end",
    ]
    changed = np.flatnonzero((np.diff(levels, axis=0) != 0).any(axis=1)) + 1
    for i in changed:
        lines.append(f"#{int(ticks[i])}")
        for k in np.flatnonzero(levels[i] != levels[i - 1]):
            lines.append(f"{int(levels[i, k])}{ids[k]}")
    if len(ticks) > 1 and (len(changed) == 0 or changed[-1] != len(ticks) - 1):
        lines.append(f"#{int(ticks[-1])}")  # keep the record's length
    return "\n".join(lines) + "\n"


def write_vcd(
    trace: LogicTrace,
    file: str | os.PathLike | TextIO,
    pins: Sequence[str] | None = None,
    names: Mapping[str, str] | None = None,
    date: str | None = None,
) -> None:
    """Write a logic trace as a VCD file.

    The contents are exactly :func:`~bitscope.vcd.to_vcd`'s.

    Parameters
    ----------
    trace : bitscope.scope.LogicTrace
        The capture to export.
    file : str or os.PathLike or file-like
        A path to write, or an open text stream.
    pins, names, date
        As for :func:`~bitscope.vcd.to_vcd`.
    """
    text = to_vcd(trace, pins=pins, names=names, date=date)
    if isinstance(file, str | os.PathLike):
        with open(file, "w", encoding="ascii", newline="\n") as handle:
            handle.write(text)
    else:
        file.write(text)
