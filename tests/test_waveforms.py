"""Wavetable builders.

Pure functions, so the shapes are verified with no instrument attached. Their
behaviour on real hardware is covered by the harmonic-signature tests in
``test_hardware.py``.
"""

from __future__ import annotations

import itertools

import pytest

from bitscope.generator import (
    sawtooth_table,
    sine_table,
    square_table,
    tone_sum_table,
    triangle_table,
)

BUILDERS = [sine_table, triangle_table, sawtooth_table, square_table]


@pytest.mark.parametrize("builder", BUILDERS)
def test_tables_are_the_requested_length(builder):
    assert len(builder(256)) == 256
    assert len(builder()) == 1024


@pytest.mark.parametrize("builder", BUILDERS)
def test_tables_stay_within_the_encodable_range(builder):
    """Values outside [0, 1] would clip when scaled to a byte."""
    values = builder(512)
    assert min(values) >= 0.0
    assert max(values) <= 1.0


# -- sine -----------------------------------------------------------------


def test_sine_starts_at_mid_scale_and_rises():
    values = sine_table(1024)
    assert values[0] == pytest.approx(0.5)
    assert values[1] > values[0]


def test_sine_is_centred():
    values = sine_table(1024)
    assert sum(values) / len(values) == pytest.approx(0.5, abs=1e-9)


# -- triangle -------------------------------------------------------------


def test_a_symmetric_triangle_peaks_halfway_through():
    values = triangle_table(1024, symmetry=0.5)
    assert values.index(max(values)) == pytest.approx(512, abs=1)


def test_a_symmetric_triangle_rises_and_falls_at_the_same_rate():
    values = triangle_table(1024, symmetry=0.5)
    peak = values.index(max(values))
    rise = [b - a for a, b in itertools.pairwise(values[:peak])]
    fall = [a - b for a, b in itertools.pairwise(values[peak:])]
    assert max(rise) - min(rise) < 1e-9
    assert max(fall) - min(fall) < 1e-9
    assert rise[0] == pytest.approx(fall[0], rel=1e-9)


@pytest.mark.parametrize("symmetry", [0.1, 0.25, 0.5, 0.75, 0.9])
def test_symmetry_moves_the_peak(symmetry):
    values = triangle_table(1000, symmetry=symmetry)
    assert values.index(max(values)) == pytest.approx(1000 * symmetry, abs=2)


def test_triangle_rejects_a_degenerate_symmetry():
    for bad in (0.0, 1.0, -0.1, 1.5):
        with pytest.raises(ValueError, match="symmetry"):
            triangle_table(64, symmetry=bad)


# -- sawtooth -------------------------------------------------------------


def test_a_rising_sawtooth_is_monotonic():
    values = sawtooth_table(512, rising=True)
    assert all(b > a for a, b in itertools.pairwise(values))


def test_a_falling_sawtooth_is_the_mirror_of_a_rising_one():
    rising = sawtooth_table(512, rising=True)
    falling = sawtooth_table(512, rising=False)
    assert all(r + f == pytest.approx(1.0) for r, f in zip(rising, falling, strict=True))


def test_a_sawtooth_spans_the_full_range():
    values = sawtooth_table(512)
    assert values[0] == pytest.approx(0.0)
    assert values[-1] == pytest.approx(1.0 - 1 / 512)


# -- square ---------------------------------------------------------------


def test_a_square_takes_only_two_values():
    assert set(square_table(512)) == {0.0, 1.0}


@pytest.mark.parametrize("duty", [0.1, 0.25, 0.5, 0.75, 0.9])
def test_duty_sets_the_fraction_spent_high(duty):
    values = square_table(1000, duty=duty)
    assert sum(values) / len(values) == pytest.approx(duty, abs=0.002)


def test_square_rejects_a_degenerate_duty():
    for bad in (0.0, 1.0, -0.5, 2.0):
        with pytest.raises(ValueError, match="duty"):
            square_table(64, duty=bad)


# -- summed tones ---------------------------------------------------------


@pytest.mark.parametrize(
    ("tones", "expected"),
    [
        ([1000], 1000),
        ([1000, 1500], 500),
        ([1000, 1500, 225], 25),
        ([440, 880], 440),
        ([300, 500, 700], 100),
    ],
)
def test_the_fundamental_is_the_greatest_common_divisor(tones, expected):
    """Every tone must occupy a whole number of cycles in one table period."""
    fundamental, _ = tone_sum_table(tones)
    assert fundamental == expected
    assert all(tone % fundamental == 0 for tone in tones)


def test_summed_tones_use_the_requested_headroom():
    _, table = tone_sum_table([1000, 1500], headroom=0.95)
    assert max(table) == pytest.approx(0.975, abs=1e-6)
    assert min(table) == pytest.approx(0.025, abs=1e-6)


def test_a_single_tone_sum_is_just_a_sine():
    _, summed = tone_sum_table([1000], headroom=1.0)
    plain = sine_table()
    assert all(a == pytest.approx(b, abs=1e-9) for a, b in zip(summed, plain, strict=True))


def test_tone_sum_rejects_nonsense():
    for bad in ([], [0], [-100], [1000, 0]):
        with pytest.raises(ValueError, match="positive"):
            tone_sum_table(bad)
