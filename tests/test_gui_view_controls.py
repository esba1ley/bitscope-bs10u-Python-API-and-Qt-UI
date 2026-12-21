"""The persistence and cursor control widgets shared by the curve views."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")
# controls.py imports persistence.py for its defaults, which imports pyqtgraph.
pytest.importorskip("pyqtgraph")

from bitscope.gui.views.controls import CursorControls, PersistenceControls
from bitscope.gui.views.persistence import DEFAULT_DEPTH, DEFAULT_HALF_LIFE

pytestmark = pytest.mark.gui


@pytest.fixture
def persistence(qtbot):
    widget = PersistenceControls()
    qtbot.addWidget(widget)
    return widget


@pytest.fixture
def cursors(qtbot):
    widget = CursorControls()
    qtbot.addWidget(widget)
    return widget


class TestPersistenceControls:
    """Test PersistenceControls widget."""

    def test_it_starts_off_at_the_documented_defaults(self, persistence):
        assert persistence.enabled is False
        assert persistence.depth_frames == DEFAULT_DEPTH
        assert persistence.half_life_captures == DEFAULT_HALF_LIFE

    def test_depth_is_dead_while_persistence_is_off(self, persistence):
        """A live control that does nothing is worse than a greyed-out one."""
        assert not persistence.depth.isEnabled()
        persistence.persist.setChecked(True)
        assert persistence.depth.isEnabled()

    def test_the_half_life_is_dead_until_fade_is_on(self, persistence):
        persistence.persist.setChecked(True)
        assert not persistence.half_life.isEnabled()
        persistence.fade.setChecked(True)
        assert persistence.half_life.isEnabled()

    def test_the_half_life_goes_dead_again_when_persistence_goes_off(self, persistence):
        persistence.persist.setChecked(True)
        persistence.fade.setChecked(True)
        persistence.persist.setChecked(False)
        assert not persistence.half_life.isEnabled()

    @pytest.mark.parametrize("widget_name", ["persist", "fade"])
    def test_toggling_reports_a_change(self, persistence, qtbot, widget_name):
        with qtbot.waitSignal(persistence.changed, timeout=1000):
            getattr(persistence, widget_name).setChecked(True)

    def test_changing_the_depth_reports_a_change(self, persistence, qtbot):
        persistence.persist.setChecked(True)
        with qtbot.waitSignal(persistence.changed, timeout=1000):
            persistence.depth.setValue(64)
        assert persistence.depth_frames == 64

    def test_the_depth_cannot_be_set_past_what_the_trail_accepts(self, persistence):
        from bitscope.gui.views.persistence import MAXIMUM_DEPTH

        persistence.depth.setValue(10_000)
        assert persistence.depth_frames == MAXIMUM_DEPTH


class TestCursorControls:
    """Test CursorControls widget."""

    def test_both_axes_start_off(self, cursors):
        assert cursors.x_enabled is False
        assert cursors.y_enabled is False

    def test_each_axis_toggles_independently(self, cursors):
        cursors.x_cursors.setChecked(True)
        assert cursors.x_enabled is True
        assert cursors.y_enabled is False

    def test_toggling_reports_a_change(self, cursors, qtbot):
        with qtbot.waitSignal(cursors.changed, timeout=1000):
            cursors.y_cursors.setChecked(True)

    def test_the_readout_is_displayed(self, cursors):
        cursors.show_readout("X  1.000 ms   2.000 ms")
        assert cursors.readout.text() == "X  1.000 ms   2.000 ms"

    def test_an_empty_readout_leaves_no_stray_text(self, cursors):
        cursors.show_readout("X  1.000 ms")
        cursors.show_readout("")
        assert cursors.readout.text() == ""
