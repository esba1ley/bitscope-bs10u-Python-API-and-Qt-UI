"""Control panels.

Every panel follows one shape, so the window can treat them uniformly and so
each is testable without a window around it:

``changed``
    A signal, emitted whenever the user alters something.
``apply_to(settings)``
    Returns a **copy** of :class:`~bitscope.gui.acquisition.AcquisitionSettings`
    with this panel's fields filled in. It is a pure function of the widget
    state --- no side effects, nothing read back from the instrument --- which
    is what makes the panels testable by calling one method and comparing a
    dataclass.

The window folds every panel over the current settings and sends the result to
the worker in a single :meth:`~bitscope.gui.acquisition.AcquisitionController.configure`.
Panels never touch the controller, the scope or each other.
"""

from __future__ import annotations

from bitscope.gui.panels.channels import ChannelPanel
from bitscope.gui.panels.generator import GeneratorPanel
from bitscope.gui.panels.meters import MeterPanel
from bitscope.gui.panels.timebase import TimebasePanel
from bitscope.gui.panels.trigger import TriggerPanel

__all__ = [
    "ChannelPanel",
    "GeneratorPanel",
    "MeterPanel",
    "TimebasePanel",
    "TriggerPanel",
]
