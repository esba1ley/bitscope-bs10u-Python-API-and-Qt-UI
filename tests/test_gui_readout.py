"""Cursor readout formatting and the hover snap. Pure maths, no Qt."""

from __future__ import annotations

import numpy as np
import pytest

from bitscope.gui.views.readout import axis_readout, format_si, nearest_point


class TestFormatSi:
    """Values carry a unit and an SI prefix, so an axis never reads (x0.001)."""

    @pytest.mark.parametrize(
        ("value", "expected"),
        [
            (0.00042, "420.0 µs"),
            (0.0021, "2.100 ms"),
            (1.5, "1.500 s"),
            (0.0, "0.000 s"),
            (-0.0021, "-2.100 ms"),
            (1.2e-9, "1.200 ns"),
        ],
    )
    def test_it_picks_the_prefix_from_the_magnitude(self, value, expected):
        assert format_si(value, "s") == expected

    def test_large_values_take_a_positive_prefix(self):
        assert format_si(2000.2, "Hz") == "2.000 kHz"
        assert format_si(3.0e6, "Hz") == "3.000 MHz"

    @pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf")])
    def test_a_value_that_is_not_a_number_reads_as_unknown(self, value):
        """Better a dash than "nan V" on screen, or a formatting exception."""
        assert format_si(value, "V") == "--"

    def test_prefixed_is_the_default(self):
        """Nothing that already passes two positional args changes behaviour."""
        assert format_si(2000.2, "Hz") == format_si(2000.2, "Hz", prefixed=True)

    def test_an_unprefixed_unit_is_shown_plainly(self):
        """Finding 2, final whole-branch review.

        A decibel axis is already logarithmic; prefixing it read as
        "-420.0 mdB", which is not a unit any bench instrument shows.
        """
        assert format_si(-0.42, "dB", prefixed=False) == "-0.420 dB"

    def test_an_unprefixed_value_still_reports_unknown(self):
        assert format_si(float("nan"), "dB", prefixed=False) == "--"

    def test_an_unprefixed_zero_is_shown_plainly(self):
        assert format_si(0.0, "dB", prefixed=False) == "0.000 dB"


class TestAxisReadout:
    """One line per enabled axis: both cursors, the delta, sometimes 1/delta."""

    def test_it_reports_both_cursors_and_the_delta(self):
        """A sub-unit value takes its SI prefix: 0.412 V reads as 412.0 mV."""
        line = axis_readout("Y", 0.412, 3.298, "V")
        assert "412.0 mV" in line and "3.298 V" in line
        assert "Δ 2.886 V" in line
        assert line.startswith("Y")

    def test_the_delta_is_unsigned(self):
        """Which cursor the user dragged first is not a measurement.

        Only the delta is order-free: the two positions are still reported in
        the order given, so the whole line differs.
        """
        forward = axis_readout("X", 0.2, 0.7, "s")
        backward = axis_readout("X", 0.7, 0.2, "s")
        assert "Δ 500.0 ms" in forward
        assert "Δ 500.0 ms" in backward

    def test_the_reciprocal_is_included_when_asked_for(self):
        line = axis_readout("X", 0.00021, 0.00071, "s", reciprocal=True)
        assert "1/Δ 2.000 kHz" in line

    def test_the_reciprocal_is_omitted_when_not_asked_for(self):
        assert "1/Δ" not in axis_readout("X", 0.00021, 0.00071, "s")

    def test_a_zero_delta_has_no_reciprocal(self):
        """1/0 is not a frequency, and must not raise on screen."""
        line = axis_readout("X", 0.5, 0.5, "s", reciprocal=True)
        assert "1/Δ --" in line

    def test_an_unprefixed_axis_is_shown_plainly(self):
        """Finding 2, final whole-branch review: no mdB on a spectrum's Y axis."""
        line = axis_readout("Y", -0.4, -0.9, "dB", prefixed=False)
        assert "mdB" not in line
        assert "-0.400 dB" in line and "-0.900 dB" in line
        assert "Δ 0.500 dB" in line


class TestNearestPoint:
    """The hover snap, computed in pixel space rather than data space."""

    def test_it_finds_the_nearest_sample(self):
        xs = np.array([0.0, 1.0, 2.0, 3.0])
        ys = np.array([0.0, 10.0, 20.0, 30.0])
        found = nearest_point([("CHA", xs, ys)], 1.9, 19.0, 1.0, 1.0)
        assert found == ("CHA", 2.0, 20.0)

    def test_it_picks_the_nearer_of_two_curves(self):
        xs = np.array([0.0, 1.0, 2.0])
        found = nearest_point(
            [("CHA", xs, np.array([0.0, 0.0, 0.0])), ("CHB", xs, np.array([5.0, 5.0, 5.0]))],
            1.0,
            4.6,
            1.0,
            1.0,
        )
        assert found[0] == "CHB"

    def test_the_axes_are_weighted_by_their_own_scales(self):
        """A data-space distance is swamped by whichever axis carries bigger numbers.

        The two methods must actually disagree here or the test proves nothing.
        With x spanning 1 and y spanning a million, the unnormalised distances
        are 1.6e11 and 3.6e11 -- the first point wins, the x term contributing
        nothing. Normalised by each axis's own units-per-pixel they are 290 000
        and 90 000, and the second point wins. Verified by computation
        2026-09-29; see the ledger's pre-flight scan.
        """
        xs = np.array([0.0, 1.0])
        ys = np.array([0.0, 1_000_000.0])
        found = nearest_point([("CHA", xs, ys)], 1.0, 400_000.0, 0.002, 2000.0)
        assert found == ("CHA", 1.0, 1_000_000.0)

    def test_an_empty_curve_is_skipped(self):
        found = nearest_point(
            [("CHA", np.array([]), np.array([])), ("CHB", np.array([1.0]), np.array([2.0]))],
            0.0,
            0.0,
            1.0,
            1.0,
        )
        assert found == ("CHB", 1.0, 2.0)

    def test_no_curves_at_all_returns_nothing(self):
        assert nearest_point([], 0.0, 0.0, 1.0, 1.0) is None

    def test_curves_that_are_all_empty_return_nothing(self):
        assert nearest_point([("CHA", np.array([]), np.array([]))], 0.0, 0.0, 1.0, 1.0) is None

    @pytest.mark.parametrize("scale", [0.0, -1.0])
    def test_a_nonpositive_scale_is_refused(self, scale):
        with pytest.raises(ValueError, match="must be positive"):
            nearest_point([("CHA", np.array([0.0]), np.array([0.0]))], 0.0, 0.0, scale, 1.0)
