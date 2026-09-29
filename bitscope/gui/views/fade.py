"""How a persistence trail's brightness falls off with age.

Separated from the trail itself so the curve can be reasoned about and tested
without a plot, a widget or an event loop. Nothing here imports Qt.
"""

from __future__ import annotations

#: Opacity of every ghost when fade is switched off. Matches what ``XYView``
#: used before persistence became configurable, so turning fade off reproduces
#: the display this replaced.
FLAT_OPACITY = 0.25

#: Opacity of the most recent ghost when fade is on. Brighter than the flat
#: value because the trail now has somewhere to decay to.
NEWEST_OPACITY = 0.5


def ghost_opacity(age: int, *, fade: bool, half_life: float) -> float:
    r"""Return the opacity of a ghost *age* captures behind the live trace.

    With fade on the trail decays exponentially,
    :math:`\mathrm{opacity} = N \cdot 2^{-age/h}`, so that the depth and the
    fade rate stay independent of one another: a half-life says how fast a
    trace dims regardless of how many are kept, whereas a linear ramp to zero
    over the whole trail would re-scale everything on screen whenever the depth
    changed.

    The curve asymptotes rather than reaching zero. What removes a ghost is the
    depth, not the fade.

    Parameters
    ----------
    age : int
        Captures since this frame was the live one. The newest ghost is 0.
    fade : bool
        Whether to fade at all. When false every ghost sits at
        :data:`FLAT_OPACITY`.
    half_life : float
        Captures over which a ghost halves in brightness. Ignored when *fade*
        is false, but still validated, so that a bad value is reported when it
        is set rather than when it is first used.

    Returns
    -------
    float
        Opacity in 0..1.

    Raises
    ------
    ValueError
        If *half_life* is not positive, or *age* is negative.
    """
    if half_life <= 0:
        raise ValueError(f"half_life must be positive, got {half_life}")
    if age < 0:
        raise ValueError(f"age must not be negative, got {age}")
    if not fade:
        return FLAT_OPACITY
    return NEWEST_OPACITY * 0.5 ** (age / half_life)
