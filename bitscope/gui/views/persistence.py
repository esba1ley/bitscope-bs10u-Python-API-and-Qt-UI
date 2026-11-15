"""The trail of past frames drawn behind a plot's live curves.

Persistence makes visible what a single trace cannot: jitter, drift, and a
glitch that fires once in fifty captures. D-0015 settled how it is drawn ---
overlaid lines at low opacity, not a density heatmap --- after the heatmap was
built and found to couple its fidelity to the zoom level.

The trail knows nothing about which view owns it. A *frame* is one capture's
worth of curves, however many that is, so a depth means the same thing whether
one channel is enabled or two.

Not to be confused with :class:`bitscope.analysis.PersistenceAccumulator`,
which is the density-histogram machinery D-0015 declined to render.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING

import pyqtgraph as pg

from bitscope.gui.views.fade import ghost_opacity

if TYPE_CHECKING:
    import numpy as np
    from numpy.typing import NDArray

#: Frames kept by default. What ``XYView`` used before persistence became
#: configurable.
DEFAULT_DEPTH = 24

#: Captures over which a ghost halves in brightness, by default.
DEFAULT_HALF_LIFE = 8.0

#: The deepest trail offered. Measured on 2026-09-28, 128 frames of 12 000
#: points on two channels cost 7.1 ms a frame against a 33 ms budget, so the
#: ceiling is set by memory rather than by frame time --- see ARCHITECTURE.md
#: under "Displays".
MAXIMUM_DEPTH = 200

#: One frame --- a sequence of ``(xs, ys, colour)`` tuples, one per curve.
Frame = Sequence[tuple["NDArray[np.floating]", "NDArray[np.floating]", str]]


class PersistenceTrail:
    """Ghost copies of recent frames, behind the live curves of one plot.

    Parameters
    ----------
    plot : pyqtgraph.PlotItem
        The plot to draw into.

    Attributes
    ----------
    frames : int
        How many frames are currently held.
    """

    def __init__(self, plot: pg.PlotItem):
        self._plot = plot
        self._frames: list[list[pg.PlotDataItem]] = []
        self._depth = DEFAULT_DEPTH
        self._fade = False
        self._half_life = DEFAULT_HALF_LIFE

    # -- configuration -----------------------------------------------------

    def configure(self, *, depth: int, fade: bool, half_life: float) -> None:
        """Set the trail's length and how fast it fades.

        Trims and restyles in place. Changing how a trail *looks* never
        destroys it --- only a change in what the data means does that, which
        is the owning view's decision, not this one's.

        Parameters
        ----------
        depth : int
            Frames to keep, 1 to :data:`MAXIMUM_DEPTH`.
        fade : bool
            Whether older frames dim.
        half_life : float
            Captures over which a frame halves in brightness.

        Raises
        ------
        ValueError
            If *depth* is outside 1..:data:`MAXIMUM_DEPTH`, or *half_life* is
            not positive.
        """
        if not 1 <= depth <= MAXIMUM_DEPTH:
            raise ValueError(f"depth must be 1..{MAXIMUM_DEPTH}, got {depth}")
        if half_life <= 0:
            raise ValueError(f"half_life must be positive, got {half_life}")
        self._depth, self._fade, self._half_life = depth, fade, half_life
        self._trim()
        self._restyle()

    # -- state -------------------------------------------------------------

    @property
    def frames(self) -> int:
        """How many frames are currently held."""
        return len(self._frames)

    @property
    def _items(self) -> list[pg.PlotDataItem]:
        """Every ghost curve, oldest frame first. For tests and restyling."""
        return [item for frame in self._frames for item in frame]

    # -- drawing -----------------------------------------------------------

    def push(self, items: Frame) -> None:
        """Demote one frame's curves to ghosts.

        Parameters
        ----------
        items : sequence of tuple
            One ``(xs, ys, colour)`` per curve in the frame.
        """
        ghosts = []
        for xs, ys, colour in items:
            # No ``name=``: a named item registers a legend entry, and a full
            # trail would then put one row per ghost in the legend.
            ghost = self._plot.plot(xs, ys, pen=pg.mkPen(colour, width=1))
            # Every item defaults to zValue 0, so without this a ghost paints
            # in insertion order against the live curve --- newest ghosts on
            # top of the very trace the trail exists to frame. Behind,
            # always, regardless of how many live curves the view adds later.
            ghost.setZValue(-1)
            ghosts.append(ghost)
        self._frames.append(ghosts)
        self._trim()
        self._restyle()

    def clear(self) -> None:
        """Drop the whole trail."""
        for item in self._items:
            self._plot.removeItem(item)
        self._frames.clear()

    # -- internals ---------------------------------------------------------

    def _trim(self) -> None:
        while len(self._frames) > self._depth:
            for item in self._frames.pop(0):
                self._plot.removeItem(item)

    def _restyle(self) -> None:
        newest = len(self._frames) - 1
        for position, frame in enumerate(self._frames):
            opacity = ghost_opacity(
                newest - position, fade=self._fade, half_life=self._half_life
            )
            for item in frame:
                item.setOpacity(opacity)
