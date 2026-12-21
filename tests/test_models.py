"""Device model constants and their provenance."""

from __future__ import annotations

import pytest

from bitscope.models import (
    MODELS,
    UNIT_CONSTANTS,
    Constant,
    DeviceModel,
    Evidence,
    Provenance,
    identify,
)


def test_this_unit_is_known():
    assert "BS001003" in MODELS


def test_measured_constants_come_from_the_power_on_snapshot():
    model = identify("BS001003")
    assert model["pll_prescale_n"] == 3
    assert model["pll_multiplier_m"] == 40
    assert model["capture_buffer_bytes"] == 12288


def test_every_constant_declares_its_provenance():
    """Phase 2 exit criterion: no constant may be unannotated."""
    for revision, model in MODELS.items():
        for name, entry in model.constants.items():
            assert isinstance(entry.provenance, Provenance), f"{revision}.{name}"


def test_unknown_constants_hold_no_value():
    for model in MODELS.values():
        for name, entry in model.constants.items():
            if entry.provenance is Provenance.UNKNOWN:
                assert entry.value is None, name


def test_untrusted_constants_explain_themselves():
    """An inherited or unknown value is only useful if it says why."""
    for model in MODELS.values():
        for name, entry in model.unverified().items():
            assert entry.note, f"{name} is {entry.provenance.value} with no note"


def test_require_refuses_an_inherited_value():
    model = identify("BS001003")
    with pytest.raises(ValueError, match="inherited-unverified"):
        model.require("awg_wavetable_size")


def test_unit1_primary_clock_rate_is_measured_not_inherited(unit1_model):
    """Settled on the bench against an NTP-traceable reference, 2026-09-20.

    It was upstream's BS05 figure until then, and the whole time axis rests on
    it. See ARCHITECTURE.md, "Primary clock". The measured value is unit 1's,
    so it comes from the units file, not from the revision's model.
    """
    assert unit1_model.require("primary_clock_rate_hz") == pytest.approx(40.0027e6, rel=1e-4)


def test_unidentified_unit_is_typical_everywhere():
    model = identify("BS001003")
    for name in sorted(UNIT_CONSTANTS):
        assert model.constants[name].provenance is Provenance.TYPICAL, name
    assert model.constants["primary_clock_rate_hz"].value == 40_000_000


def test_require_refuses_an_unknown_value():
    model = identify("BS001003")
    with pytest.raises(ValueError, match="unknown"):
        model.require("analog_ranges")


def test_require_allows_a_measured_value():
    assert identify("BS001003").require("pll_multiplier_m") == 40


def test_require_raises_key_error_for_an_absent_constant():
    with pytest.raises(KeyError):
        identify("BS001003").require("no_such_constant")


def test_an_unknown_revision_does_not_raise():
    """Upstream refuses to run at all on an unrecognised revision; we do not."""
    model = identify("BS999999")
    assert isinstance(model, DeviceModel)
    assert model.revision == "BS999999"


def test_an_unknown_revision_marks_everything_unknown():
    model = identify("BS999999")
    assert model.unverified() == model.constants
    assert all(c.value is None for c in model.constants.values())


def test_an_unknown_revision_still_refuses_to_hand_out_values():
    with pytest.raises(ValueError, match="unknown"):
        identify("BS999999").require("capture_buffer_bytes")


def test_trusted_classification():
    assert Constant(1, Provenance.MEASURED).trusted
    assert Constant(1, Provenance.DERIVED).trusted
    assert Constant(1, Provenance.DOCUMENTED).trusted
    assert not Constant(1, Provenance.INHERITED).trusted
    assert not Constant(None, Provenance.UNKNOWN).trusted


def test_summary_flags_the_untrustworthy():
    summary = identify("BS001003").summary()
    assert "BitScope BS10U Pocket Analyzer" in summary
    assert "?" in summary
    assert "not yet trustworthy" in summary


def test_get_returns_a_default_for_absent_keys():
    assert identify("BS001003").get("no_such_constant", "fallback") == "fallback"


def test_provisional_values_are_not_trusted():
    """A number resting on an unverified assumption must not be handed out.

    No constant on this unit is provisional any more --- the voltage scale was
    the last, and was referred to an external rail on 2026-09-20 --- so the
    mechanism is exercised against a constructed model rather than a live
    constant. It has to keep working: the next unfamiliar BitScope will have
    provisional values again.
    """
    model = DeviceModel(
        revision="BS000000",
        name="test",
        constants={"made_up": Constant(1.23, Provenance.PROVISIONAL, "for this test")},
    )
    assert not model.constants["made_up"].trusted
    with pytest.raises(ValueError, match="provisional"):
        model.require("made_up")


def test_the_voltage_scale_is_referred_to_an_external_reference(unit1_model):
    """It rested on the AWG's own assumed amplitude, which was circular.

    Referred to an Arduino's 3.3 V rail (2026-09-20, about 2 %), then to a
    multimeter at the channel pin (2026-12-21, about 0.5 %; D-0036). See
    ARCHITECTURE, "Absolute voltage scale, re-anchored to a meter".
    """
    model = unit1_model
    assert model.require("converter_scale_v") == pytest.approx(18.3916)
    assert model.require("counts_per_volt") == pytest.approx(4562.5)


def test_each_channel_carries_its_own_zero(unit1_model):
    """Each channel keeps its own measured zero.

    One constant stood in for both, and its note recorded two different
    measurements: 22496 on A, 22464 on B.
    """
    model = unit1_model
    assert model.require("channel_a_zero_counts") == 22496
    assert model.require("channel_b_zero_counts") == 22464
    assert "zero_volt_counts" not in model.constants


def test_each_channel_carries_its_own_gain(unit1_model):
    """Each channel keeps its own gain, both measured against one reference.

    Until 2026-12-21 channel B's was 1.0 by construction, the anchor having
    been taken on B. Both are now measured against the same meter reading,
    so neither channel is the reference for the other (D-0036).
    """
    model = unit1_model
    assert model.require("channel_a_gain") == pytest.approx(0.99920)
    assert model.require("channel_b_gain") == pytest.approx(1.00224)
    assert model.constants["channel_a_gain"].provenance is Provenance.MEASURED
    assert model.constants["channel_b_gain"].provenance is Provenance.MEASURED


def test_provisional_is_distinct_from_derived():
    """DERIVED is computed from measurements; PROVISIONAL rests on an assumption."""
    assert Provenance.PROVISIONAL is not Provenance.DERIVED
    assert Constant(1, Provenance.DERIVED).trusted
    assert not Constant(1, Provenance.PROVISIONAL).trusted


def test_typical_is_not_trusted():
    assert not Constant(1, Provenance.TYPICAL).trusted


def test_evidence_is_frozen_and_optional():
    entry = Constant(1, Provenance.MEASURED, evidence=Evidence(date="2026-09-20", method="m"))
    assert entry.evidence.method == "m"
    assert Constant(1, Provenance.MEASURED).evidence is None
    with pytest.raises(AttributeError):
        entry.evidence.date = "x"


def test_model_constants_cannot_be_mutated():
    with pytest.raises(TypeError):
        identify("BS001003").constants["x"] = Constant(1, Provenance.MEASURED)


def test_unit_constants_are_all_present():
    assert set(identify("BS001003").constants) >= UNIT_CONSTANTS
    assert len(UNIT_CONSTANTS) == 14


def test_sample_rates_are_split():
    model = identify("BS001003")
    assert model["max_logic_sample_rate_sa_per_s"] == 40e6
    assert model["max_analog_sample_rate_sa_per_s"] == 20e6
    assert model.constants["max_logic_sample_rate_sa_per_s"].provenance is Provenance.DOCUMENTED
    assert model["timebase_tolerance_ppm"] == 100
    assert "max_sample_rate_sa_per_s" not in model.constants


def test_summary_names_the_serial():
    model = DeviceModel("R", "N", {}, serial="X", units_source="f#X")
    assert "X" in model.summary()
    assert "f#X" in model.summary()
    assert "unknown" in DeviceModel("R", "N", {}).summary()
