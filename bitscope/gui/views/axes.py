"""Axis items with behaviour pyqtgraph does not offer out of the box."""

from __future__ import annotations

import math

import pyqtgraph as pg

__all__ = ["DecadeLogAxis"]


class DecadeLogAxis(pg.AxisItem):
    """A logarithmic axis labelled only at powers of ten.

    pyqtgraph's log axis labels whatever tick values its spacing heuristic
    produces, which on a narrow span means labels at 2, 3, 5 times a decade and
    on a wide one means a crowded mixture. Only the decades carry information
    worth reading off a spectrum, so only the decades are labelled; the
    intermediate ticks are still drawn, unlabelled, because they are what makes
    a log axis readable as logarithmic in the first place.

    Values are log10 of the data, because that is what pyqtgraph hands an axis
    in log mode.
    """

    def __init__(self, *args, logarithmic: bool = True, **kwargs):
        super().__init__(*args, **kwargs)
        self._logarithmic = logarithmic

    def set_logarithmic(self, logarithmic: bool) -> None:
        """Choose decade labelling, or fall back to ordinary linear ticks.

        The waterfall can show either scale, and a linear axis labelled in
        powers of ten would be nonsense --- its coordinates are hertz, not
        exponents.

        Parameters
        ----------
        logarithmic : bool
        """
        self._logarithmic = logarithmic
        self.picture = None
        self.update()

    def tickValues(self, minVal, maxVal, size):  # noqa: N802, N803 - pyqtgraph's names
        """Return decade ticks as the major level, and 2..9 as an unlabelled minor."""
        if not self._logarithmic:
            return super().tickValues(minVal, maxVal, size)
        low, high = sorted((minVal, maxVal))
        first, last = math.floor(low), math.ceil(high)
        decades = [
            float(exponent) for exponent in range(first, last + 1) if low <= exponent <= high
        ]

        minors = []
        for exponent in range(first, last + 1):
            for step in range(2, 10):
                value = exponent + math.log10(step)
                if low <= value <= high:
                    minors.append(value)
        return [(1.0, decades), (None, minors)]

    def tickStrings(self, values, scale, spacing):  # noqa: N802 - pyqtgraph's name
        """Label decades as powers of ten; leave every other tick bare."""
        if not self._logarithmic:
            return super().tickStrings(values, scale, spacing)
        if spacing != 1.0:
            return ["" for _ in values]
        return [f"10{_superscript(round(value))}" for value in values]


#: Digits and the minus sign as Unicode superscripts, so an exponent can be
#: rendered inline without markup.
_SUPERSCRIPTS = {
    "-": "⁻",
    **{str(d): c for d, c in zip("0123456789", "⁰¹²³⁴⁵⁶⁷⁸⁹", strict=True)},
}


def _superscript(exponent: int) -> str:
    """Render an integer exponent in Unicode superscript digits."""
    return "".join(_SUPERSCRIPTS[character] for character in str(exponent))
