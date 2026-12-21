"""The converter window model and counts-to-volts conversion."""

from __future__ import annotations

import itertools
from dataclasses import replace
from pathlib import Path

import pytest

from bitscope.calibrate import (
    FULL_SCALE_COUNTS,
    CalibrationError,
    ChannelCorrection,
    ConverterCalibration,
    calibration_for,
    corrections_for,
)
from bitscope.models import DeviceModel, Provenance, identify
from bitscope.units import load_units, resolve_model

# Unit 1's calibration, resolved from the bench file by explicit path (the same
# resolution the ``unit1_model`` fixture performs); the revision's own model
# carries only TYPICAL constants. Module scope keeps the many tests below terse.
CAL = calibration_for(
    resolve_model(
        identify("BS001003"),
        "BSVXIUHK",
        load_units(Path(__file__).parent.parent / "bench" / "units.yaml"),
    )
)


def test_the_model_carries_a_calibration():
    assert isinstance(CAL, ConverterCalibration)


def test_an_unknown_model_has_no_calibration():
    with pytest.raises(CalibrationError, match="no converter calibration"):
        calibration_for(identify("BS999999"))


# -- the affine map -------------------------------------------------------


def test_register_and_volts_round_trip():
    for value in (0.1, 0.25, 0.5, 0.75, 0.95):
        assert CAL.volts_to_register(CAL.register_to_volts(value)) == pytest.approx(value)


def test_both_ends_use_the_same_map():
    """The measured finding: Lo and Hi are not different mechanisms."""
    bottom, top = CAL.window(0.3, 0.3)
    assert bottom == pytest.approx(top)


def test_a_wider_register_span_gives_a_wider_window():
    narrow = CAL.window(0.4, 0.5)
    wide = CAL.window(0.2, 0.9)
    assert (wide[1] - wide[0]) > (narrow[1] - narrow[0])


# -- the clamp ------------------------------------------------------------


def test_the_window_bottom_pins_below_the_clamp():
    """Measured: ConverterLo stops having an effect below ~0.08."""
    pinned = CAL.window(0.02, 0.9)[0]
    assert pinned == CAL.bottom_limit_v
    assert CAL.window(0.05, 0.9)[0] == pinned
    assert CAL.window(CAL.lo_min, 0.9)[0] == pinned


def test_above_the_clamp_the_bottom_tracks_the_register():
    below = CAL.window(0.20, 0.9)[0]
    above = CAL.window(0.30, 0.9)[0]
    assert above > below
    assert above - below == pytest.approx(CAL.scale_v * 0.10, rel=1e-9)


def test_requesting_a_window_below_the_clamp_widens_rather_than_fails():
    lo, _ = CAL.settings_for(-20.0, 5.0)
    assert lo == CAL.lo_min


# -- selecting a window ---------------------------------------------------


@pytest.mark.parametrize(
    ("low", "high"),
    [(0.0, 3.3), (-2.0, 2.0), (0.0, 5.0), (-4.0, 8.0), (1.0, 1.5)],
)
def test_a_selected_window_is_the_one_requested(low, high):
    lo, hi = CAL.settings_for(low, high)
    bottom, top = CAL.window(lo, hi)
    assert bottom == pytest.approx(low, abs=1e-6)
    assert top == pytest.approx(high, abs=1e-6)


def test_an_inverted_window_is_refused():
    with pytest.raises(CalibrationError, match="must exceed"):
        CAL.settings_for(3.0, 1.0)
    with pytest.raises(CalibrationError, match="must exceed"):
        CAL.settings_for(1.0, 1.0)


def test_a_window_beyond_the_top_of_range_is_refused_with_the_limit():
    with pytest.raises(CalibrationError, match="top of the range"):
        CAL.settings_for(0.0, 50.0)


# -- counts to volts ------------------------------------------------------


def test_count_extremes_map_to_the_window_edges():
    lo, hi = CAL.settings_for(0.0, 3.3)
    volts = CAL.counts_to_volts([0, FULL_SCALE_COUNTS], lo, hi)
    assert volts[0] == pytest.approx(0.0, abs=1e-6)
    assert volts[1] == pytest.approx(3.3, abs=1e-6)


def test_mid_scale_lands_mid_window():
    lo, hi = CAL.settings_for(-2.0, 2.0)
    assert CAL.counts_to_volts([FULL_SCALE_COUNTS // 2], lo, hi)[0] == pytest.approx(
        0.0, abs=1e-3
    )


def test_counts_and_volts_round_trip():
    lo, hi = CAL.settings_for(-1.0, 4.0)
    counts = [0, 1000, 20000, 40000, 65535]
    volts = CAL.counts_to_volts(counts, lo, hi)
    assert CAL.volts_to_counts(volts, lo, hi) == pytest.approx(counts, abs=1e-6)


def test_eight_bit_counts_use_an_eight_bit_full_scale():
    """Fast capture modes return one byte per sample, not two.

    ``counts_to_volts`` divided by a fixed 16-bit full scale regardless, so
    every capture at 2 MSa/s or above --- where the planner switches to a
    1-byte mode --- came back compressed 256x toward the window bottom and
    looked flat. Measured on the bench: a 5.02 V square read 0.019 V
    peak-to-peak. JOURNAL C-27.
    """
    lo, hi = CAL.settings_for(0.0, 3.3)
    volts = CAL.counts_to_volts([0, 255], lo, hi, full_scale=255)
    assert volts[0] == pytest.approx(0.0, abs=1e-6)
    assert volts[1] == pytest.approx(3.3, abs=1e-6)


def test_eight_bit_counts_round_trip():
    lo, hi = CAL.settings_for(-1.0, 4.0)
    counts = [0, 35, 128, 217, 255]
    volts = CAL.counts_to_volts(counts, lo, hi, full_scale=255)
    assert CAL.volts_to_counts(volts, lo, hi, full_scale=255) == pytest.approx(counts, abs=1e-6)


def test_the_full_scale_defaults_to_sixteen_bit():
    """The 2-byte modes are the common case and must be unaffected."""
    lo, hi = CAL.settings_for(0.0, 3.3)
    assert CAL.counts_to_volts([FULL_SCALE_COUNTS], lo, hi) == pytest.approx(
        CAL.counts_to_volts([FULL_SCALE_COUNTS], lo, hi, full_scale=FULL_SCALE_COUNTS)
    )


def test_conversion_is_monotonic():
    lo, hi = CAL.settings_for(0.0, 3.3)
    volts = CAL.counts_to_volts(range(0, 65536, 4096), lo, hi)
    assert all(b > a for a, b in itertools.pairwise(volts))


def test_resolution_is_reported_for_the_widest_window():
    assert 0.0 < CAL.resolution_v < 0.001  # sub-millivolt per count


def test_a_degenerate_window_is_refused():
    degenerate = ConverterCalibration(
        scale_v=18.49, offset_v=-7.61, lo_min=0.08, hi_max=0.95, bottom_limit_v=-5.22
    )
    with pytest.raises(CalibrationError, match="degenerate"):
        degenerate.volts_to_counts([1.0], 0.5, 0.5)


def test_the_calibration_declares_that_it_is_absolute():
    """The scale rested on the AWG's own assumed amplitude, which was circular.

    Referred to an external 3.3 V rail on 2026-09-20. ``is_absolute`` says the
    scale is anchored to something outside the instrument; it does not claim
    high accuracy, and the constant's note carries the ~2% that the reference
    itself contributes.
    """
    assert CAL.is_absolute is True


def test_an_unknown_model_names_what_is_missing():
    with pytest.raises(CalibrationError, match="converter_offset_v"):
        calibration_for(identify("BS999999"))


# -- per-channel correction -----------------------------------------------


def test_a_correction_defaults_to_identity():
    """An unmeasured channel must pass volts through unchanged, not guess."""
    correction = ChannelCorrection()
    assert correction.apply([0.0, 1.0, -2.5]) == [0.0, 1.0, -2.5]
    assert correction.is_absolute is False


def test_a_correction_applies_gain_then_offset():
    correction = ChannelCorrection(gain=2.0, offset_v=0.5)
    assert correction.apply([0.0, 1.0]) == [0.5, 2.5]


def test_apply_and_unapply_round_trip():
    """``unapply`` exists for trigger levels and window bounds.

    They travel the other way: the caller names a voltage at the input and
    the device wants it in converter terms.
    """
    correction = ChannelCorrection(gain=1.0008, offset_v=-0.0049)
    for volt in (-5.0, 0.0, 1.65, 9.9):
        assert correction.unapply(correction.apply([volt])[0]) == pytest.approx(volt)


def test_corrections_are_built_for_both_channels(unit1_model):
    corrections = corrections_for(unit1_model)
    assert sorted(corrections) == ["A", "B"]
    assert corrections["A"].gain == pytest.approx(0.99920)
    assert corrections["B"].gain == pytest.approx(1.00224)


def test_an_unknown_model_gets_identity_corrections():
    """An unfamiliar BitScope stays usable; it just cannot claim to be absolute."""
    corrections = corrections_for(identify("BS999999"))
    assert corrections["A"].gain == 1.0
    assert corrections["A"].offset_v == 0.0
    assert corrections["A"].is_absolute is False


def _model_with(**overrides):
    """Return the BS001003 model with the named constants' provenance replaced."""
    base = identify("BS001003")
    constants = dict(base.constants)
    for name, provenance in overrides.items():
        constants[name] = replace(constants[name], provenance=Provenance[provenance])
    return DeviceModel(base.revision, base.name, constants)


def test_a_typical_offset_is_not_absolute():
    """A trusted gain does not vouch for an untrusted (TYPICAL) offset (D-0032)."""
    model = _model_with(channel_a_gain="MEASURED", channel_a_offset_v="TYPICAL")
    assert corrections_for(model)["A"].is_absolute is False


def test_trusted_gain_and_offset_are_absolute():
    """Both constants trusted makes the channel absolute (D-0032)."""
    model = _model_with(channel_b_gain="MEASURED", channel_b_offset_v="MEASURED")
    assert corrections_for(model)["B"].is_absolute is True


def test_unit1_channels_are_absolute(unit1_model):
    """Unit 1's gains and offsets are both trusted, so both channels read absolute."""
    corrections = corrections_for(unit1_model)
    assert corrections["A"].is_absolute is True
    assert corrections["B"].is_absolute is True


def test_a_measured_scale_with_a_typical_offset_is_not_absolute():
    """The converter's flag needs every volt-carrying constant trusted (D-0032)."""
    model = _model_with(
        converter_scale_v="MEASURED",
        converter_offset_v="TYPICAL",
        converter_bottom_limit_v="MEASURED",
    )
    assert calibration_for(model).is_absolute is False


def test_a_measured_scale_with_a_typical_bottom_limit_is_not_absolute():
    model = _model_with(
        converter_scale_v="MEASURED",
        converter_offset_v="MEASURED",
        converter_bottom_limit_v="TYPICAL",
    )
    assert calibration_for(model).is_absolute is False


def test_all_three_converter_constants_trusted_is_absolute():
    model = _model_with(
        converter_scale_v="MEASURED",
        converter_offset_v="DERIVED",
        converter_bottom_limit_v="MEASURED",
    )
    assert calibration_for(model).is_absolute is True


def test_unit1_converter_is_absolute(unit1_model):
    assert calibration_for(unit1_model).is_absolute is True
