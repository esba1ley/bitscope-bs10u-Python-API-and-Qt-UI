"""Device model constants and their provenance."""

from __future__ import annotations

import pytest

from bitscope.models import MODELS, Constant, DeviceModel, Provenance, identify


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


def test_the_primary_clock_rate_is_measured_not_inherited():
    """Settled on the bench against an NTP-traceable reference, 2026-09-20.

    It was upstream's BS05 figure until then, and the whole time axis rests on
    it. See ARCHITECTURE.md, "Primary clock".
    """
    model = identify("BS001003")
    assert model.require("primary_clock_rate_hz") == pytest.approx(40.0027e6, rel=1e-4)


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
    """A number resting on an unverified assumption must not be handed out."""
    model = identify("BS001003")
    assert model.constants["counts_per_volt"].provenance is Provenance.PROVISIONAL
    assert not model.constants["counts_per_volt"].trusted
    with pytest.raises(ValueError, match="provisional"):
        model.require("counts_per_volt")


def test_the_measured_zero_is_trusted():
    """Driven ground, stable to 0.005% of full scale, confirmed two ways."""
    model = identify("BS001003")
    assert model.constants["zero_volt_counts"].provenance is Provenance.MEASURED
    assert model.require("zero_volt_counts") == 22490


def test_provisional_is_distinct_from_derived():
    """DERIVED is computed from measurements; PROVISIONAL rests on an assumption."""
    assert Provenance.PROVISIONAL is not Provenance.DERIVED
    assert Constant(1, Provenance.DERIVED).trusted
    assert not Constant(1, Provenance.PROVISIONAL).trusted
