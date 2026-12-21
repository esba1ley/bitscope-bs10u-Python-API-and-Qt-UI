"""The opacity curve behind the persistence trail. Pure maths, no Qt."""

from __future__ import annotations

import itertools

import pytest

from bitscope.gui.views.fade import FLAT_OPACITY, NEWEST_OPACITY, ghost_opacity


class TestGhostOpacity:
    """opacity = NEWEST * 0.5 ** (age / half_life), or flat when fade is off."""

    def test_fade_off_is_flat_at_every_age(self):
        for age in (0, 1, 7, 200):
            assert ghost_opacity(age, fade=False, half_life=8.0) == FLAT_OPACITY

    def test_the_newest_ghost_is_at_full_ghost_opacity(self):
        assert ghost_opacity(0, fade=True, half_life=8.0) == pytest.approx(NEWEST_OPACITY)

    def test_one_half_life_halves_it(self):
        assert ghost_opacity(8, fade=True, half_life=8.0) == pytest.approx(NEWEST_OPACITY / 2)

    def test_two_half_lives_quarter_it(self):
        assert ghost_opacity(16, fade=True, half_life=8.0) == pytest.approx(NEWEST_OPACITY / 4)

    def test_it_decays_monotonically(self):
        values = [ghost_opacity(age, fade=True, half_life=5.0) for age in range(40)]
        assert all(b < a for a, b in itertools.pairwise(values))

    def test_it_asymptotes_rather_than_reaching_zero(self):
        """Depth sets the cutoff, not the fade -- so nothing is ever exactly 0."""
        assert ghost_opacity(1000, fade=True, half_life=8.0) > 0.0

    def test_a_shorter_half_life_fades_faster(self):
        assert ghost_opacity(8, fade=True, half_life=2.0) < ghost_opacity(
            8, fade=True, half_life=16.0
        )

    @pytest.mark.parametrize("half_life", [0.0, -1.0])
    @pytest.mark.parametrize("fade", [True, False])
    def test_a_nonpositive_half_life_is_refused(self, fade, half_life):
        """Validated when set, not when first used -- so fade=False still raises."""
        with pytest.raises(ValueError, match="half_life must be positive"):
            ghost_opacity(1, fade=fade, half_life=half_life)

    def test_a_negative_age_is_refused(self):
        with pytest.raises(ValueError, match="age must not be negative"):
            ghost_opacity(-1, fade=True, half_life=8.0)
