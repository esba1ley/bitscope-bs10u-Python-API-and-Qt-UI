r"""Converting raw sample counts to volts.

The analog front end has no discrete ranges. ``ConverterLo`` and ``ConverterHi``
each select one end of a **continuous** input window, and both pass through the
*same* affine map:

.. math::

   v = \mathrm{scale} \times n + \mathrm{offset}

Counts then span that window linearly, so the complete model is::

    bottom_v = scale * ConverterLo + offset
    top_v    = scale * ConverterHi + offset
    volts    = bottom_v + (count / 65535) * (top_v - bottom_v)

This was established by sweeping the registers and measuring where the
generator's 0 V and 3.3 V rails land; see ``.claude/ARCHITECTURE.md``. The two
registers were found to share a slope to within 0.39 % and an offset to within
0.26 %, with cross-coupling below 0.2 %.

What this settles, and what it does not
---------------------------------------
The **structure** is settled and needs no voltage reference: one affine map,
applied independently to each end, no discrete ranges, no cross-coupling. That
conclusion was invariant to the generator's assumed amplitude, because both ends
inherited that assumption equally.

The **absolute scale** is anchored but not sharp. ``scale`` and ``offset`` were
referred on 2026-09-20 to an external regulated rail — an Arduino's nominal
3.3 V regulator output — replacing the generator amplitude previously assumed,
which was circular. :attr:`is_absolute <ConverterCalibration.is_absolute>`
therefore reports ``True``, meaning only *referred to something outside the
instrument*. The uncertainty is **~2 %** and is entirely the rail's own: a
nominal LDO output is not a calibrated source. One reading from a trusted meter
replaces that with the meter's accuracy and needs no new model.

The shared converter is only half of it. ``ConverterLo`` and ``ConverterHi`` are
single registers — one ADC window chopped between the channels — so a difference
between the channels lives in :class:`ChannelCorrection`, applied after this.
"""

from __future__ import annotations

from dataclasses import dataclass

from bitscope.errors import BitScopeError

#: Raw counts span this range regardless of the window selected.
FULL_SCALE_COUNTS = 65535


class CalibrationError(BitScopeError):
    """A requested voltage window cannot be selected."""


@dataclass(frozen=True)
class ConverterCalibration:
    """The affine map between converter register values and volts.

    Parameters
    ----------
    scale_v : float
        Volts per unit of ``ConverterLo``/``ConverterHi``.
    offset_v : float
        Volts corresponding to a register value of zero.
    lo_min : float
        Below this, ``ConverterLo`` stops having any effect and the window
        bottom pins at :attr:`bottom_limit_v`. Measured, not inherited.
    hi_max : float
        Largest usable ``ConverterHi``.
    bottom_limit_v : float
        The window bottom actually reached once ``ConverterLo`` is clamped.
    is_absolute : bool
        Whether the converter is traceable to a known voltage reference: its
        scale, offset and bottom limit all trusted (D-0032). ``False`` while
        any rests on a typical or assumed value, in which case every voltage
        produced is self-consistent but not calibrated.
    """

    scale_v: float
    offset_v: float
    lo_min: float
    hi_max: float
    bottom_limit_v: float
    is_absolute: bool = False

    def register_to_volts(self, value: float) -> float:
        """Map one converter register value to the voltage it selects."""
        return self.scale_v * value + self.offset_v

    def volts_to_register(self, volts: float) -> float:
        """Map a voltage to the converter register value that selects it."""
        return (volts - self.offset_v) / self.scale_v

    def window(self, converter_lo: float, converter_hi: float) -> tuple[float, float]:
        """Return the input window a converter setting selects.

        Parameters
        ----------
        converter_lo, converter_hi : float
            Register values in [0, 1).

        Returns
        -------
        tuple of float
            ``(bottom_v, top_v)``. The bottom respects the measured clamp.
        """
        bottom = (
            self.bottom_limit_v
            if converter_lo <= self.lo_min
            else self.register_to_volts(converter_lo)
        )
        return bottom, self.register_to_volts(converter_hi)

    def settings_for(self, low_v: float, high_v: float) -> tuple[float, float]:
        """Return the converter setting that selects a requested window.

        Parameters
        ----------
        low_v, high_v : float
            Desired window, in volts.

        Returns
        -------
        tuple of float
            ``(converter_lo, converter_hi)``.

        Raises
        ------
        CalibrationError
            If the window is inverted or lies outside what the device can
            select.
        """
        if not high_v > low_v:
            raise CalibrationError(f"high_v must exceed low_v, got {low_v}..{high_v}")
        lo = self.volts_to_register(low_v)
        hi = self.volts_to_register(high_v)
        if hi > self.hi_max:
            raise CalibrationError(
                f"{high_v} V needs ConverterHi {hi:.3f}, above the usable "
                f"maximum {self.hi_max}; the top of the range is "
                f"{self.register_to_volts(self.hi_max):.2f} V"
            )
        if lo < self.lo_min:
            # Not an error: the bottom simply pins, widening the window.
            lo = self.lo_min
        return lo, hi

    def counts_to_volts(
        self,
        counts,
        converter_lo: float,
        converter_hi: float,
        full_scale: int = FULL_SCALE_COUNTS,
    ) -> list[float]:
        """Convert raw sample counts to volts for a given converter setting.

        Parameters
        ----------
        counts : iterable of int
            Raw counts as returned by :class:`~bitscope.capture.Capture`.
        converter_lo, converter_hi : float
            The setting the capture was taken with.
        full_scale : int
            Count corresponding to the top of the window. **Pass
            :attr:`~bitscope.capture.Capture.full_scale`**: the fast capture
            modes return one byte per sample, not two, so this is 255 rather
            than 65535 at every rate from 2 MSa/s upward. Defaulting it to
            16 bits regardless made those captures come back compressed 256x
            toward the window bottom and look flat. See JOURNAL C-27.

        Returns
        -------
        list of float
            Volts.
        """
        bottom, top = self.window(converter_lo, converter_hi)
        span = top - bottom
        return [bottom + (count / full_scale) * span for count in counts]

    def volts_to_counts(
        self,
        volts,
        converter_lo: float,
        converter_hi: float,
        full_scale: int = FULL_SCALE_COUNTS,
    ) -> list[float]:
        """Convert volts to the raw counts they would produce.

        ``full_scale`` matches :meth:`counts_to_volts`.
        """
        bottom, top = self.window(converter_lo, converter_hi)
        span = top - bottom
        if span == 0:
            raise CalibrationError("degenerate window")
        return [(value - bottom) / span * full_scale for value in volts]

    @property
    def resolution_v(self) -> float:
        """Volts per count at the widest selectable window."""
        bottom, top = self.window(self.lo_min, self.hi_max)
        return (top - bottom) / FULL_SCALE_COUNTS


@dataclass(frozen=True)
class ChannelCorrection:
    """Maps converter volts to true input volts, for one channel.

    ``ConverterLo`` and ``ConverterHi`` are single registers: one ADC window,
    chopped between channels. A per-channel difference therefore cannot live in
    :class:`ConverterCalibration`, which describes that shared converter. It
    lives here, in the channel's own analog front end ahead of the ADC.

    Identity by default, so an unknown model still converts and simply reports
    ``is_absolute = False`` for that channel rather than refusing.

    Parameters
    ----------
    gain : float
        Multiplies the converter's volts.
    offset_v : float
        Added after the gain. Established by grounding the channel.
    is_absolute : bool
        Whether this channel's gain was referred to a reference outside the
        instrument. Never means "accurate" --- the reference contributes its
        own uncertainty, recorded in the constant's note.
    """

    gain: float = 1.0
    offset_v: float = 0.0
    is_absolute: bool = False

    def apply(self, volts) -> list[float]:
        """Convert converter volts to input volts.

        Parameters
        ----------
        volts : iterable of float

        Returns
        -------
        list of float
        """
        return [self.gain * value + self.offset_v for value in volts]

    def unapply(self, volt: float) -> float:
        """Convert one input voltage back to converter volts.

        Scalar rather than a sequence because the callers are a trigger level
        and two window bounds, never a record.

        Parameters
        ----------
        volt : float

        Returns
        -------
        float
        """
        return (volt - self.offset_v) / self.gain


def corrections_for(model) -> dict[str, ChannelCorrection]:
    """Build the per-channel corrections for a device model.

    A channel with no constants established gets the identity correction and
    ``is_absolute = False``, so an unrecognised BitScope stays usable.

    A channel is absolute only when its gain **and** its offset are both
    trusted (D-0032). "Absolute" vouches for zero as well as scale: a measured
    gain with a ``TYPICAL`` offset is not absolute, and neither is a channel
    whose offset entry is missing. The rule is per channel, so the two channels
    of one unit may differ.

    Parameters
    ----------
    model : bitscope.models.DeviceModel

    Returns
    -------
    dict of str to ChannelCorrection
        Keyed ``"A"`` and ``"B"``.
    """
    corrections = {}
    for name in ("A", "B"):
        prefix = f"channel_{name.lower()}_"
        gain = model.get(prefix + "gain")
        offset_v = model.get(prefix + "offset_v")
        gain_entry = model.constants.get(prefix + "gain")
        offset_entry = model.constants.get(prefix + "offset_v")
        is_absolute = (
            gain_entry is not None
            and offset_entry is not None
            and gain_entry.trusted
            and offset_entry.trusted
        )
        corrections[name] = ChannelCorrection(
            gain=1.0 if gain is None else gain,
            offset_v=0.0 if offset_v is None else offset_v,
            is_absolute=is_absolute,
        )
    return corrections


def calibration_for(model) -> ConverterCalibration:
    """Build the converter calibration for a device model.

    Parameters
    ----------
    model : bitscope.models.DeviceModel
        The attached device's model.

    Returns
    -------
    ConverterCalibration

    Raises
    ------
    CalibrationError
        If the model carries no converter calibration.
    """
    names = (
        "converter_scale_v",
        "converter_offset_v",
        "converter_lo_min",
        "converter_hi_max",
        "converter_bottom_limit_v",
    )
    try:
        values = {name: model[name] for name in names}
    except KeyError as exc:
        raise CalibrationError(
            f"no converter calibration for {model.revision}: missing {exc}"
        ) from None

    # An unknown model carries the same keys with value None, so a missing
    # calibration must be caught by value rather than by key.
    absent = sorted(name for name, value in values.items() if value is None)
    if absent:
        raise CalibrationError(
            f"no converter calibration for {model.revision}: "
            f"{', '.join(absent)} not established for this model"
        )

    return ConverterCalibration(
        scale_v=values["converter_scale_v"],
        offset_v=values["converter_offset_v"],
        lo_min=values["converter_lo_min"],
        hi_max=values["converter_hi_max"],
        bottom_limit_v=values["converter_bottom_limit_v"],
        # Traceable only once every constant that carries volts is referred
        # to a reference. The scale alone is not enough: a measured scale with
        # a typical offset or bottom limit still reports volts partly assumed
        # (D-0032). lo_min and hi_max are register codes, not volts.
        is_absolute=all(
            model.constants[name].trusted
            for name in ("converter_scale_v", "converter_offset_v", "converter_bottom_limit_v")
        ),
    )
