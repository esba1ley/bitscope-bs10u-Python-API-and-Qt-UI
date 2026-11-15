"""The persistence trail: ghost frames behind a plot's live curves."""

from __future__ import annotations

from itertools import pairwise

import numpy as np
import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyqtgraph")

import pyqtgraph as pg

from bitscope.gui.views.fade import FLAT_OPACITY, NEWEST_OPACITY
from bitscope.gui.views.persistence import PersistenceTrail

pytestmark = pytest.mark.gui


def frame(offset=0.0, colour="#1f77b4"):
    """One frame of one curve."""
    xs = np.linspace(0.0, 1.0, 16)
    return [(xs, xs + offset, colour)]


@pytest.fixture
def plot(qtbot):
    """Create a plot widget registered with qtbot for clean destruction."""
    widget = pg.PlotWidget()
    qtbot.addWidget(widget)
    return widget


@pytest.fixture
def trail(plot):
    return PersistenceTrail(plot.getPlotItem())


class TestTrail:
    """Test frame management and trimming."""

    def test_it_starts_empty(self, trail):
        assert trail.frames == 0

    def test_pushing_adds_a_frame(self, trail):
        trail.push(frame())
        assert trail.frames == 1

    def test_it_is_trimmed_to_the_depth(self, trail):
        trail.configure(depth=3, fade=False, half_life=8.0)
        for index in range(10):
            trail.push(frame(offset=index))
        assert trail.frames == 3

    def test_a_frame_is_every_curve_in_it(self, trail):
        """Depth counts frames, not curves, so two channels still make one.

        Counting curves would make the same depth mean different things
        depending on how many channels are enabled, and would let a trim cut a
        two-channel frame in half.
        """
        trail.configure(depth=2, fade=False, half_life=8.0)
        xs = np.linspace(0.0, 1.0, 8)
        for _ in range(5):
            trail.push([(xs, xs, "#1f77b4"), (xs, xs + 1, "#ff9f1c")])
        assert trail.frames == 2
        assert len(trail._items) == 4, "two frames of two curves"

    def test_clearing_drops_everything(self, trail):
        for _ in range(4):
            trail.push(frame())
        trail.clear()
        assert trail.frames == 0

    def test_lowering_the_depth_trims_immediately(self, trail):
        """Not on the next push -- the user expects the screen to respond."""
        trail.configure(depth=10, fade=False, half_life=8.0)
        for index in range(10):
            trail.push(frame(offset=index))
        trail.configure(depth=3, fade=False, half_life=8.0)
        assert trail.frames == 3


class TestOpacity:
    """Test opacity computation and styling."""

    def test_without_fade_every_ghost_is_flat(self, trail):
        trail.configure(depth=8, fade=False, half_life=8.0)
        for _ in range(5):
            trail.push(frame())
        assert {round(item.opacity(), 6) for item in trail._items} == {FLAT_OPACITY}

    def test_with_fade_the_newest_is_brightest(self, trail):
        trail.configure(depth=8, fade=True, half_life=4.0)
        for index in range(5):
            trail.push(frame(offset=index))
        opacities = [item.opacity() for item in trail._items]
        # _items holds oldest first, so brightness must increase along it.
        # pairwise, not zip(xs, xs[1:], strict=True): those differ in length by
        # one and strict=True raises. Also what ruff RUF007 wants.
        assert all(b > a for a, b in pairwise(opacities))
        assert opacities[-1] == pytest.approx(NEWEST_OPACITY)

    def test_changing_the_half_life_restyles_without_clearing(self, trail):
        trail.configure(depth=8, fade=True, half_life=16.0)
        for index in range(5):
            trail.push(frame(offset=index))
        before = [item.opacity() for item in trail._items]
        trail.configure(depth=8, fade=True, half_life=2.0)
        after = [item.opacity() for item in trail._items]
        assert trail.frames == 5, "restyling must not destroy the trail"
        assert after[0] < before[0], "the oldest ghost faded further"

    def test_turning_fade_off_returns_every_ghost_to_flat(self, trail):
        trail.configure(depth=8, fade=True, half_life=4.0)
        for index in range(5):
            trail.push(frame(offset=index))
        trail.configure(depth=8, fade=False, half_life=4.0)
        assert {round(item.opacity(), 6) for item in trail._items} == {FLAT_OPACITY}


class TestPlotIntegration:
    """Test interaction with plot widgets."""

    def test_ghosts_are_added_to_and_removed_from_the_plot(self, plot, trail):
        trail.configure(depth=2, fade=False, half_life=8.0)
        before = len(plot.getPlotItem().items)
        for index in range(6):
            trail.push(frame(offset=index))
        assert len(plot.getPlotItem().items) == before + 2
        trail.clear()
        assert len(plot.getPlotItem().items) == before

    def test_ghosts_do_not_join_the_legend(self, plot, trail):
        """A named item registers a legend entry -- 24 ghosts, 24 rows of CHA."""
        legend = plot.getPlotItem().addLegend()
        plot.getPlotItem().plot([0, 1], [0, 1], name="CHA")
        before = len(legend.items)
        trail.configure(depth=8, fade=False, half_life=8.0)
        for index in range(8):
            trail.push(frame(offset=index))
        assert len(legend.items) == before

    def test_ghosts_paint_behind_the_live_curve(self, plot, trail):
        """A ghost must never sit on top of the trace it exists to frame."""
        live = plot.getPlotItem().plot([0, 1], [0, 1])
        trail.push(frame())
        assert trail._items[0].zValue() < live.zValue()

    @pytest.mark.parametrize("depth", [0, -1, 201])
    def test_an_impossible_depth_is_refused(self, trail, depth):
        with pytest.raises(ValueError, match="depth must be"):
            trail.configure(depth=depth, fade=False, half_life=8.0)
