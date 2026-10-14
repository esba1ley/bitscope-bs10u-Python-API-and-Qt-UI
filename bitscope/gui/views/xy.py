"""The X/Y display: channel A against channel B, with time eliminated.

A Lissajous figure. Plotting two signals against each other rather than against
time makes the *relationship* between them the visible thing: a straight line
means they are in phase, an ellipse that they are not, and the ellipse's shape
gives the phase difference directly. A closed figure with lobes means their
frequencies are in a small integer ratio, which is how the display was used to
compare an unknown frequency against a reference long before counters were
cheap.

**This needs both channels.** With one enabled there is nothing to plot against,
and the view says so rather than showing an empty box --- and says so where the
user is looking, because "why is this blank" is otherwise a puzzle whose answer
lives in a different panel.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np
import pyqtgraph as pg
from PySide6.QtWidgets import QCheckBox, QHBoxLayout, QLabel, QWidget

from bitscope.gui.views.base import DEFAULT_REFRESH_HZ, ThrottledView
from bitscope.gui.views.controls import CursorControls, PersistenceControls
from bitscope.gui.views.cursors import CursorOverlay
from bitscope.gui.views.persistence import PersistenceTrail

if TYPE_CHECKING:
    from bitscope.scope import TraceSet

#: Shown when only one channel is being captured.
NEEDS_BOTH = "X/Y needs both channels — enable B in the Channels panel"

#: Pen for the figure. Deliberately not a channel colour --- the trace belongs
#: to neither axis, and colouring it like one would imply that it did.
FIGURE_COLOUR = "#2a9d8f"


class XYView(ThrottledView):
    """Channel A plotted against channel B.

    Parameters
    ----------
    refresh_hz : float
        Repaint rate.
    parent : QWidget, optional
    """

    def __init__(self, refresh_hz: float = DEFAULT_REFRESH_HZ, parent: QWidget | None = None):
        super().__init__(refresh_hz, parent)

        self.square = QCheckBox("Equal axes")
        self.square.setChecked(True)
        self.square.setToolTip(
            "Lock the aspect ratio, so a circle looks like a circle and the "
            "figure's shape can be read"
        )
        self.square.toggled.connect(self._apply_aspect)
        #: Says why the plot is empty when it is.
        self.status = QLabel("")

        controls = QHBoxLayout()
        controls.addWidget(self.square)
        controls.addStretch(1)
        controls.addWidget(self.status)
        bar = QWidget()
        bar.setLayout(controls)

        self.plot = pg.PlotWidget()
        self.plot.setBackground(None)
        self.plot.showGrid(x=True, y=True, alpha=0.3)
        # Start qualified. An axis that looks calibrated before any trace has
        # said so is worse than one that admits it does not know.
        self._absolute = {"A": False, "B": False}
        self._apply_axis_labels()
        self._curve = self.plot.plot(pen=pg.mkPen(FIGURE_COLOUR, width=1))
        self._apply_aspect()

        self.persistence = PersistenceControls()
        self.persistence.changed.connect(self._apply_persistence)
        self.cursors = CursorControls()
        self.cursors.changed.connect(self._apply_cursors)

        self.trail = PersistenceTrail(self.plot.getPlotItem())
        self.overlay = CursorOverlay(self.plot.getPlotItem(), x_unit="V", y_unit="V")
        self.overlay.readoutChanged.connect(lambda _text: self._show_readout())
        self.plot.scene().sigMouseMoved.connect(self._on_hover)

        second = QHBoxLayout()
        second.addWidget(self.persistence)
        second.addWidget(self.cursors, 1)
        second_bar = QWidget()
        second_bar.setLayout(second)

        self._layout.addWidget(bar)
        self._layout.addWidget(second_bar)
        self._layout.addWidget(self.plot, 1)

    # -- state -------------------------------------------------------------

    def clear(self) -> None:
        """Blank the figure and drop any persistence trail."""
        super().clear()
        self._curve.setData([], [])
        self.trail.clear()
        self.overlay.set_curves([])
        self.status.setText("")

    def draw(self, traces: TraceSet) -> None:
        """Plot A against B, or explain why it cannot."""
        if not {"A", "B"} <= set(traces.channels):
            self._curve.setData([], [])
            self.trail.clear()
            self.overlay.set_curves([])
            self.status.setText(NEEDS_BOTH)
            return
        self.status.setText("")

        a, b = traces["A"], traces["B"]
        # Both channels come from one capture and so are the same length, but
        # trusting that would turn a future asymmetry into a broadcast error
        # rather than a short plot.
        width = min(len(a.volts), len(b.volts))

        if self.persistence.enabled:
            # getOriginalDataset(), not getData(): harmless here since this
            # view never enables a pyqtgraph axis transform, but getData()
            # returns the DISPLAY dataset and would silently double-transform
            # a ghost the day this view gains one (Finding 1, final review
            # --- see spectrum.py, which did).
            previous_x, previous_y = self._curve.getOriginalDataset()
            if previous_x is not None and len(previous_x):
                self.trail.push([(previous_x, previous_y, FIGURE_COLOUR)])

        self._curve.setData(np.asarray(b.volts[:width]), np.asarray(a.volts[:width]))
        self.overlay.set_curves(
            [("A against B", np.asarray(b.volts[:width]), np.asarray(a.volts[:width]))]
        )

        self._set_axis_provenance(a.volts_are_absolute, b.volts_are_absolute)

    # -- internals ---------------------------------------------------------

    def _set_axis_provenance(self, a_absolute: bool, b_absolute: bool) -> None:
        """Note which channels are on a traceable scale, and relabel if changed.

        Unlike the time-domain view, each axis here belongs to exactly one
        channel --- B across, A up --- so each takes its own channel's answer
        rather than the conservative one over both. One channel's scale may be
        traceable while the other's is not (D-0022), and merging them would
        hide a good scale behind a bad one on an axis the bad one never
        touches.
        """
        if (a_absolute, b_absolute) == (self._absolute["A"], self._absolute["B"]):
            return
        self._absolute = {"A": a_absolute, "B": b_absolute}
        self._apply_axis_labels()

    def _apply_axis_labels(self) -> None:
        """Name each axis, saying plainly when its scale is not traceable."""
        # Units are given either way, so pyqtgraph can pick SI prefixes. The
        # numbers are volts in both cases; what the qualifier reports is
        # whether the scale is referred to anything outside the instrument.
        for edge, channel in (("left", "A"), ("bottom", "B")):
            suffix = "" if self._absolute[channel] else " (uncalibrated)"
            self.plot.setLabel(edge, f"channel {channel}{suffix}", units="V")

    def _apply_persistence(self) -> None:
        if not self.persistence.enabled:
            self.trail.clear()
            return
        self.trail.configure(
            depth=self.persistence.depth_frames,
            fade=self.persistence.fade_enabled,
            half_life=self.persistence.half_life_captures,
        )

    def _apply_cursors(self) -> None:
        self.overlay.set_enabled(x=self.cursors.x_enabled, y=self.cursors.y_enabled)

    def _on_hover(self, position) -> None:
        """Show the sample under the pointer alongside the cursor readout."""
        hovered = ""
        if self.plot.sceneBoundingRect().contains(position):
            point = self.plot.getPlotItem().getViewBox().mapSceneToView(position)
            hovered = self.overlay.hover_text(point.x(), point.y())
        self._show_readout(hovered)

    def _show_readout(self, hovered: str = "") -> None:
        """Assemble the one readout label from the cursors and the hover."""
        parts = [part for part in (self.overlay.readout(), hovered) if part]
        self.cursors.show_readout("   ·   ".join(parts))

    def _apply_aspect(self) -> None:
        """Lock or release the 1:1 aspect ratio.

        Locked by default: the whole point of the display is the figure's
        *shape*, and an unlocked aspect ratio turns every ellipse into whatever
        the window happens to be, which is the one thing that must not be read
        off it.
        """
        self.plot.setAspectLocked(self.square.isChecked(), ratio=1.0)
