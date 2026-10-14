"""Turning cursor positions and pointer positions into text.

Kept free of Qt so that the formatting and the nearest-sample search can be
tested directly. :class:`~bitscope.gui.views.cursors.CursorOverlay` supplies
the coordinates; everything about how they read is here.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

import numpy as np
from numpy.typing import NDArray

#: Shown in place of a value that is not a number, and in place of a
#: reciprocal whose delta is zero.
UNKNOWN = "--"

#: SI prefixes by power of a thousand, from pico to giga. Wide enough for
#: nanoseconds at one end and megahertz at the other, which bounds this
#: instrument comfortably.
_PREFIXES = ((-4, "p"), (-3, "n"), (-2, "µ"), (-1, "m"), (0, ""), (1, "k"), (2, "M"), (3, "G"))


def format_si(value: float, unit: str, digits: int = 4, *, prefixed: bool = True) -> str:
    """Format *value* with an SI prefix and *unit*.

    Parameters
    ----------
    value : float
        The quantity, in base SI units.
    unit : str
        Unit symbol, without a prefix --- ``"s"``, ``"V"``, ``"Hz"``.
    digits : int, optional
        Significant digits to show.
    prefixed : bool, optional
        Whether to scale *value* and choose an SI prefix. False for a unit
        that is already logarithmic, such as decibels --- a prefix on dB
        reads as "millidecibels", which is not a reading any bench instrument
        shows. With this false, *value* is shown plainly to ``digits - 1``
        decimal places.

    Returns
    -------
    str
        For example ``"420.0 µs"``. :data:`UNKNOWN` if *value* is not
        finite.
    """
    if not math.isfinite(value):
        return UNKNOWN
    if not prefixed:
        return f"{value:.{digits - 1}f} {unit}"
    if value == 0.0:
        return f"{0.0:.{digits - 1}f} {unit}"

    power = math.floor(math.log10(abs(value)) / 3)
    lowest, highest = _PREFIXES[0][0], _PREFIXES[-1][0]
    power = max(lowest, min(highest, power))
    prefix = dict(_PREFIXES)[power]

    scaled = value / (1000.0**power)
    # Significant digits, not decimal places: 2.100 ms and 420.0 us should both
    # read to four figures rather than to a fixed number of decimals.
    decimals = max(0, digits - 1 - math.floor(math.log10(abs(scaled))))
    return f"{scaled:.{decimals}f} {prefix}{unit}"


def axis_readout(
    name: str,
    first: float,
    second: float,
    unit: str,
    *,
    reciprocal: bool = False,
    reciprocal_unit: str = "Hz",
    prefixed: bool = True,
) -> str:
    """Build one axis's line of the cursor readout.

    Parameters
    ----------
    name : str
        Axis label, ``"X"`` or ``"Y"``.
    first, second : float
        The two cursor positions, in base SI units.
    unit : str
        Unit symbol for this axis.
    reciprocal : bool, optional
        Whether to append ``1/Δ``. Meaningful on a time axis, where the
        reciprocal of an interval is a frequency; meaningless on a frequency or
        a voltage axis.
    reciprocal_unit : str, optional
        Unit for that reciprocal.
    prefixed : bool, optional
        Whether *first*, *second* and the delta take an SI prefix --- see
        :func:`format_si`. False for an axis already logarithmic, such as
        decibels. The reciprocal, where shown, always takes its own prefix:
        it is never asked for on an axis that would also set this false.

    Returns
    -------
    str
    """
    delta = abs(second - first)
    parts = [
        name,
        format_si(first, unit, prefixed=prefixed),
        format_si(second, unit, prefixed=prefixed),
        f"Δ {format_si(delta, unit, prefixed=prefixed)}",
    ]
    if reciprocal:
        # A zero delta is an ordinary state -- the cursors start together and
        # the user drags them apart -- so it reads as unknown rather than
        # raising or showing an infinity.
        shown = format_si(1.0 / delta, reciprocal_unit) if delta else UNKNOWN
        parts.append(f"1/Δ {shown}")
    return "   ".join(parts)


def nearest_point(
    curves: Sequence[tuple[str, NDArray[np.floating], NDArray[np.floating]]],
    x: float,
    y: float,
    x_per_pixel: float,
    y_per_pixel: float,
) -> tuple[str, float, float] | None:
    """Find the sample nearest ``(x, y)`` across every curve.

    Distance is measured in **pixels**, not in data units. The two axes carry
    different quantities --- seconds against volts, hertz against decibels ---
    so a data-space distance is dominated by whichever axis happens to hold the
    larger numbers, and would snap to a point far from the pointer whenever the
    view is zoomed anisotropically.

    Parameters
    ----------
    curves : sequence of tuple
        One ``(label, xs, ys)`` per curve. Empty curves are skipped.
    x, y : float
        Pointer position, in data coordinates.
    x_per_pixel, y_per_pixel : float
        Data units per pixel on each axis, used to normalise the distance.

    Returns
    -------
    tuple or None
        ``(label, x, y)`` for the nearest sample, or ``None`` if there are no
        samples at all.

    Raises
    ------
    ValueError
        If either scale is not positive.
    """
    if x_per_pixel <= 0 or y_per_pixel <= 0:
        raise ValueError(
            f"x_per_pixel and y_per_pixel must be positive, got {x_per_pixel}, {y_per_pixel}"
        )

    best: tuple[str, float, float] | None = None
    best_distance = math.inf
    for label, xs, ys in curves:
        if len(xs) == 0:
            continue
        dx = (np.asarray(xs, dtype=float) - x) / x_per_pixel
        dy = (np.asarray(ys, dtype=float) - y) / y_per_pixel
        squared = dx * dx + dy * dy
        index = int(np.argmin(squared))
        if squared[index] < best_distance:
            best_distance = float(squared[index])
            best = (label, float(xs[index]), float(ys[index]))
    return best
