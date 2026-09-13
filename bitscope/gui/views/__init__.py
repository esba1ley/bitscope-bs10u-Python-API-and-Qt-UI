"""Display widgets. Each is handed data and draws it; none drives the device.

Every view derives from :class:`~bitscope.gui.views.base.ThrottledView`, so all
of them share one rule: keep the newest trace set, repaint on a timer, and drop
what arrived in between. Acquisition rate and display rate stay independent.
"""

from __future__ import annotations

from bitscope.gui.views.base import CHANNEL_COLOURS, DEFAULT_REFRESH_HZ, ThrottledView
from bitscope.gui.views.scope import ScopeView
from bitscope.gui.views.spectrum import SpectrumView
from bitscope.gui.views.waterfall import WaterfallView
from bitscope.gui.views.xy import XYView

__all__ = [
    "CHANNEL_COLOURS",
    "DEFAULT_REFRESH_HZ",
    "ScopeView",
    "SpectrumView",
    "ThrottledView",
    "WaterfallView",
    "XYView",
]
