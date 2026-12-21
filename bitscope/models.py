"""Per-model device constants, with the provenance of every value.

Upstream ``scopething`` hard-codes one block of constants behind
``if revision == 'BS000501'`` and raises on anything else. That is why it cannot
drive a BS10U at all: the constants and the identification are welded together,
so an unrecognised device is not merely under-configured but unusable.

This module separates the two. :func:`identify` always returns a
:class:`DeviceModel`; an unknown revision yields one whose constants are all
:attr:`Provenance.UNKNOWN` rather than an exception. An unfamiliar BitScope
stays usable at the register level, which is exactly the position this project
started from.

Every constant carries a :class:`Provenance` saying how it was established.
That distinction is load-bearing: values inherited from a BS05 are *provisional*
for this model, and Phase 4's calibration work must know which numbers it is
allowed to trust.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import Enum
from types import MappingProxyType
from typing import Any


class Provenance(Enum):
    """How a constant's value was established."""

    MEASURED = "measured"
    """Established by direct measurement on this unit.

    Usually a register read. Also covers a quantity measured against an
    external reference, which is the only way to reach anything no register
    reports --- the primary clock rate, for instance. The note says which, and
    carries the uncertainty where an external reference was involved.
    """

    DERIVED = "derived"
    """Computed or inferred from measured values. The inference is in the note."""

    DOCUMENTED = "documented"
    """Stated by surviving vendor documentation."""

    INHERITED = "inherited-unverified"
    """Taken from upstream's BS05 block and **not** confirmed on this model."""

    PROVISIONAL = "provisional"
    """Computed from a measurement that rests on an unverified assumption.

    Distinct from :attr:`DERIVED`, which is computed from measured values only.
    A provisional value is a real number with a real caveat, and is deliberately
    **not** trusted: the assumption it rests on is named in the note.
    """

    TYPICAL = "typical"
    """Representative of the model, not established on this unit.

    A vendor nominal, or another unit's measurement. Lets an uncalibrated unit
    convert counts to volts and ticks to seconds while saying plainly that
    nothing about *it* has been measured. Not trusted.
    """

    UNKNOWN = "unknown"
    """Not yet established. The value is ``None``."""


#: Provenances whose values may be relied upon for this specific unit.
TRUSTED = frozenset({Provenance.MEASURED, Provenance.DERIVED, Provenance.DOCUMENTED})


#: The constants that differ from one physical unit to the next.
UNIT_CONSTANTS = frozenset(
    {
        "primary_clock_rate_hz",
        "converter_scale_v",
        "converter_offset_v",
        "converter_lo_min",
        "converter_hi_max",
        "converter_bottom_limit_v",
        "counts_per_volt",
        "converter_window_v",
        "channel_a_gain",
        "channel_b_gain",
        "channel_a_offset_v",
        "channel_b_offset_v",
        "channel_a_zero_counts",
        "channel_b_zero_counts",
    }
)


@dataclass(frozen=True)
class Evidence:
    """Structured evidence behind a constant that came from a units file.

    Parameters
    ----------
    date : str or None, optional
        When the measurement was made.
    uncertainty : Any, optional
        The stated uncertainty, in whatever form the source gives it.
    reference : str or None, optional
        The external reference the measurement was made against.
    method : str or None, optional
        How it was measured.
    source : str or None, optional
        Where the full record lives, e.g. a path under ``bench/evidence/``.
    """

    date: str | None = None
    uncertainty: Any = None
    reference: str | None = None
    method: str | None = None
    source: str | None = None


@dataclass(frozen=True)
class Constant:
    """One device constant and the evidence behind it.

    Parameters
    ----------
    value : Any
        The value, or ``None`` when the provenance is
        :attr:`Provenance.UNKNOWN`.
    provenance : Provenance
        How the value was established.
    note : str, optional
        Evidence, inference, or the reason it is still unknown.
    evidence : Evidence or None, optional
        Structured evidence, present only for constants read from a units file.
    """

    value: Any
    provenance: Provenance
    note: str = ""
    evidence: Evidence | None = None

    @property
    def trusted(self) -> bool:
        """Whether this value may be relied upon for the unit in hand."""
        return self.provenance in TRUSTED

    def __str__(self) -> str:
        """Render as ``value (provenance)``."""
        return f"{self.value} ({self.provenance.value})"


@dataclass(frozen=True)
class DeviceModel:
    """The constants for one hardware model.

    Parameters
    ----------
    revision : str
        The revision string the device reports, e.g. ``'BS001003'``.
    name : str
        Human-readable model name.
    constants : mapping of str to Constant
        Named constants with their provenance. Frozen into a read-only
        mapping on construction.
    serial : str or None, optional
        The unit's serial number, when known.
    units_source : str or None, optional
        ``"<path>#<serial>"`` when a units-file entry was applied.
    label : str or None, optional
        A human-readable name for the unit.
    """

    revision: str
    name: str
    constants: Mapping[str, Constant]
    serial: str | None = None
    units_source: str | None = None
    label: str | None = None

    def __post_init__(self) -> None:
        """Freeze ``constants`` into a read-only mapping."""
        object.__setattr__(self, "constants", MappingProxyType(dict(self.constants)))

    def __getitem__(self, key: str) -> Any:
        """Return a constant's value, without regard to provenance."""
        return self.constants[key].value

    def get(self, key: str, default: Any = None) -> Any:
        """Return a constant's value, or ``default`` if absent."""
        entry = self.constants.get(key)
        return default if entry is None else entry.value

    def require(self, key: str) -> Any:
        """Return a constant's value, refusing anything not trusted.

        Use this where a wrong number would silently corrupt results --- a
        sample rate or a calibration coefficient --- rather than merely
        inconvenience the caller.

        Raises
        ------
        KeyError
            If no such constant exists.
        ValueError
            If the constant is inherited-unverified or unknown.
        """
        entry = self.constants[key]
        if not entry.trusted:
            raise ValueError(
                f"{key!r} for {self.revision} is {entry.provenance.value}"
                f"{': ' + entry.note if entry.note else ''}. "
                f"Establish it on the bench before relying on it."
            )
        return entry.value

    def unverified(self) -> dict[str, Constant]:
        """Return every constant that is not yet trustworthy for this unit."""
        return {k: v for k, v in self.constants.items() if not v.trusted}

    def summary(self) -> str:
        """Render a table of constants, values and provenance."""
        width = max(len(k) for k in self.constants) if self.constants else 0
        lines = [
            f"{self.name} ({self.revision})",
            f"serial: {self.serial or 'unknown'} ({self.units_source or 'no units entry'})",
            "",
        ]
        for key in sorted(self.constants):
            entry = self.constants[key]
            mark = " " if entry.trusted else "?"
            lines.append(
                f"{mark} {key:{width}s}  {entry.value!s:>14s}  {entry.provenance.value}"
            )
        unverified = self.unverified()
        if unverified:
            lines += ["", f"{len(unverified)} constant(s) marked '?' are not yet trustworthy."]
        return "\n".join(lines)


def _bs001003() -> DeviceModel:
    """Build the model for the BS10U Pocket Analyzer, revision 03."""
    measured = Provenance.MEASURED
    documented = Provenance.DOCUMENTED
    derived = Provenance.DERIVED
    inherited = Provenance.INHERITED
    unknown = Provenance.UNKNOWN
    typical = Provenance.TYPICAL

    power_on = "power-on register snapshot, tests/fixtures/power_on_registers.txt"

    return DeviceModel(
        revision="BS001003",
        name="BitScope BS10U Pocket Analyzer",
        constants={
            "model_number": Constant("0010", derived, "digits 3-6 of the revision string"),
            "hardware_revision": Constant("03", derived, "digits 7-8 of the revision string"),
            "analog_channels": Constant(2, documented, "vendor product page"),
            "logic_channels": Constant(8, documented, "vendor product page"),
            "analog_bandwidth_hz": Constant(100e6, documented, "vendor product page"),
            "max_logic_sample_rate_sa_per_s": Constant(
                40e6, documented, "vendor product page (archived 2025-02-01)"
            ),
            "max_analog_sample_rate_sa_per_s": Constant(
                20e6,
                documented,
                "Data Dynamics BS10 specification sheet "
                "(reference/BS10_Specifications_PS4SV_datadynamics.html)",
            ),
            "timebase_tolerance_ppm": Constant(
                100,
                documented,
                "Data Dynamics BS10 specification sheet "
                "(reference/BS10_Specifications_PS4SV_datadynamics.html)",
            ),
            "capture_buffer_bytes": Constant(
                12288,
                documented,
                f"vendor states 12 kB; TraceIntro powers on to exactly 12288 ({power_on})",
            ),
            "pll_prescale_n": Constant(3, measured, f"PrimaryClockN, {power_on}"),
            "pll_multiplier_m": Constant(40, measured, f"PrimaryClockM, {power_on}"),
            "primary_clock_rate_hz": Constant(
                40_000_000,
                typical,
                "nominal, not measured: the vendor documents the master clock as "
                "'nominally 40 MHz' (reference/bitscope-vm-docs/"
                "the-bitscope-virtual-machine.txt:513) and rates the timebase at "
                "100 ppm (timebase_tolerance_ppm). BSVXIUHK's own measured value "
                "lives in bench/units.yaml",
            ),
            "channel_a_gain": Constant(
                1.00080,
                typical,
                "BSVXIUHK's measurement, not established on this unit. "
                "channel A's gain relative to the shared converter scale, by "
                "substitution 2026-09-20: the same 3.3 V regulator on each "
                "channel in turn, 40 s apart against a rail drifting ~0.25 mV "
                "in that span. Inherits the ~2% of converter_scale_v's "
                "reference. See ARCHITECTURE, 'Absolute voltage scale'",
            ),
            "channel_b_gain": Constant(
                1.0,
                typical,
                "BSVXIUHK's measurement, not established on this unit. "
                "1.0 **by construction, not by measurement**: the regulator "
                "anchor was taken on channel B, so the shared converter scale "
                "is already B's and its correction is definitionally identity. "
                "A bench pass measuring both channels against one reference "
                "would give both a non-trivial gain and privilege neither",
            ),
            "channel_a_zero_counts": Constant(
                22496,
                typical,
                "BSVXIUHK's measurement, not established on this unit. "
                "channel A tied to its adjacent ground pin",
            ),
            "channel_b_zero_counts": Constant(
                22464,
                typical,
                "BSVXIUHK's measurement, not established on this unit. "
                "inferred from a sine minimum, **not** a grounded input. "
                "Re-measure in the next bench pass",
            ),
            "channel_a_offset_v": Constant(
                -0.0049,
                typical,
                "BSVXIUHK's measurement, not established on this unit. "
                "from channel_a_zero_counts: a grounded channel A read "
                "+0.0049 V, so the correction removes it. Taken at a different "
                "moment and calibration state from the gains, against a "
                "reference that drifts 0.35% over half an hour (JOURNAL C-29)",
            ),
            "channel_b_offset_v": Constant(
                0.0063,
                typical,
                "BSVXIUHK's measurement, not established on this unit. "
                "from channel_b_zero_counts: a grounded channel B read "
                "-0.0063 V. Same caveat as channel_a_offset_v",
            ),
            "counts_per_volt": Constant(
                4533.1,
                typical,
                "BSVXIUHK's measurement, not established on this unit. "
                "a reciprocal, so it scales as 1/k where the volts-valued constants "
                "scale as k -- multiplying it would double the error rather than "
                "correct it. Same reference and uncertainty as converter_scale_v",
            ),
            "converter_window_v": Constant(
                (-4.9556, 9.5007),
                typical,
                "BSVXIUHK's measurement, not established on this unit. "
                "derived from the retired zero_volt_counts (22490) and "
                "counts_per_volt, and **not recomputed** when that constant was "
                "split per channel on 2026-09-21 -- the per-channel zeros, 22496 "
                "and 22464, bracket it. Nothing reads this at runtime; it is "
                "informational. Same reference and uncertainty as "
                "converter_scale_v",
            ),
            "converter_scale_v": Constant(
                18.5108,
                typical,
                "BSVXIUHK's measurement, not established on this unit. "
                "volts per unit of ConverterLo/ConverterHi, and the anchor every other "
                "voltage constant is referred to. Both registers were swept and found "
                "to share this slope within 0.39% with cross-coupling below 0.2%; that "
                "*structure* needed no voltage reference. Referred 2026-09-20 to an "
                "Arduino's 3.3 V regulator rail, replacing the AWG amplitude previously "
                "assumed -- which was circular, the generator being the thing measured. "
                "**Uncertainty ~2%**, entirely the rail's own tolerance: a nominal LDO "
                "output is not a calibrated source. The correction came to +0.11%, so "
                "the assumed value was already well inside that; this anchors the scale "
                "externally rather than sharpening it. A meter would replace the 2% with "
                "the meter's accuracy. Measured at a window clear of the converter knee, "
                "never the widest -- see converter_lo_min. The four decimals carry the "
                "fit's internal consistency, not an accuracy claim",
            ),
            "converter_offset_v": Constant(
                -7.6186,
                typical,
                "BSVXIUHK's measurement, not established on this unit. "
                "volts at a converter register value of zero; the two registers agree "
                "within 0.26%. Moves with converter_scale_v or the window mapping stops "
                "agreeing with itself. Same reference and uncertainty",
            ),
            "converter_lo_min": Constant(
                0.1292,
                typical,
                "BSVXIUHK's measurement, not established on this unit. "
                "where the fitted line meets the measured floor of -5.22 V, so the "
                "model stays continuous. The real transition is a smooth knee, not a "
                "step: the bottom is fully pinned below about 0.08 and approaches the "
                "floor asymptotically between there and ~0.15. Treating the knee as a "
                "clamp at this point keeps the worst error near 0.08 V. Upstream "
                "clamps a BS05 at 0.07, which would be inside our pinned region",
            ),
            "converter_hi_max": Constant(
                0.95,
                typical,
                "BSVXIUHK's measurement, not established on this unit. "
                "highest ConverterHi exercised without trouble. Upstream clamps a BS05 "
                "at 0.88, so the BS10 usable range extends further -- though 0.95 is "
                "the highest tried, not a demonstrated limit",
            ),
            "converter_bottom_limit_v": Constant(
                -5.2259,
                typical,
                "BSVXIUHK's measurement, not established on this unit. "
                "window bottom once ConverterLo is clamped. Same reference and "
                "uncertainty as converter_scale_v",
            ),
            "converter_lo_power_on": Constant(
                0.07575988769531250, measured, f"ConverterLo, {power_on}"
            ),
            "converter_hi_power_on": Constant(
                0.92422485351562500, measured, f"ConverterHi, {power_on}"
            ),
            "analog_lo_min": Constant(
                0.07, inherited, "upstream BS05 clamp; this unit powers on near it"
            ),
            "analog_hi_max": Constant(
                0.88,
                inherited,
                "upstream BS05 clamp, but this unit powers on at 0.9242 -- ABOVE the "
                "bound. First concrete hint the BS10 converter window differs. Phase 4",
            ),
            "awg_wavetable_size": Constant(1024, inherited, "upstream BS05 value"),
            "awg_sample_buffer_size": Constant(1024, inherited, "upstream BS05 value"),
            "awg_minimum_clock": Constant(33, inherited, "upstream BS05 value"),
            "logic_high_v": Constant(
                3.3,
                documented,
                "the header carries a 3.3 V rail; logic levels assumed to match",
            ),
            "analog_sources": Constant(
                None,
                unknown,
                "the register map contains no source-select register, and this model "
                "has no BNC and no attenuator, so bitlib's BL_SOURCE set is almost "
                "certainly a host-side abstraction with only POD realised here. "
                "Confirmable once capture works (Phase 3)",
            ),
            "analog_ranges": Constant(
                None,
                unknown,
                "a BS05 reports four ranges on POD (9.20/5.20/3.50/1.10 V). The "
                "register map has no range-select register, so these are very likely "
                "host-side presets over ConverterLo/ConverterHi rather than hardware "
                "settings. Establishing the voltages needs capture: Phase 4",
            ),
            "eeprom_contents": Constant(
                None,
                unknown,
                "deliberately not probed. Reading is safe but the adjacent 'w' opcode "
                "writes non-volatile memory irreversibly, and no specification for it "
                "survives. Not on the critical path: Phase 4 self-calibrates",
            ),
        },
    )


#: Known models, keyed by the revision string the device reports.
MODELS: dict[str, DeviceModel] = {"BS001003": _bs001003()}


def identify(revision: str) -> DeviceModel:
    """Return the model for a revision string.

    Unlike upstream, an unrecognised revision does not raise. It yields a model
    whose constants are all :attr:`Provenance.UNKNOWN`, so the device remains
    usable at the register level while making plain that nothing about it has
    been established.

    Parameters
    ----------
    revision : str
        The string reported by :meth:`bitscope.vm.VirtualMachine.revision`.

    Returns
    -------
    DeviceModel
        A known model, or a placeholder describing an unknown one.
    """
    known = MODELS.get(revision)
    if known is not None:
        return known

    note = f"revision {revision!r} is not in MODELS; nothing has been established for it"
    template = next(iter(MODELS.values()))
    return DeviceModel(
        revision=revision,
        name=f"Unknown BitScope ({revision})",
        constants={key: Constant(None, Provenance.UNKNOWN, note) for key in template.constants},
    )
