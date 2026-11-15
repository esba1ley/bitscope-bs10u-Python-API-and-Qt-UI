"""The worker driving a real instrument.

Everything in ``test_gui_acquisition.py`` uses a stand-in scope, which proves
the threading contract but says nothing about whether a serial port actually
survives being opened on a worker thread. That is the question here, and it can
only be answered with the instrument attached.

Marked both ``hardware`` and ``gui``: it needs a BS10U *and* PySide6.
"""

from __future__ import annotations

import threading

import pytest

pytest.importorskip("PySide6")

from bitscope.gui.acquisition import (
    AcquisitionController,
    AcquisitionSettings,
    AcquisitionWorker,
    GeneratorSettings,
)

pytestmark = [pytest.mark.hardware, pytest.mark.gui]


@pytest.fixture
def live(qtbot, port, loopback_channel):
    """Yield a controller driving the attached instrument, and shut it down."""
    settings = AcquisitionSettings(
        channels=(loopback_channel,), duration_s=4e-3, samples=1000, timeout_s=0.1
    )
    controller = AcquisitionController(AcquisitionWorker(port=port, settings=settings))
    with qtbot.waitSignal(controller.worker.opened, timeout=10000) as blocker:
        controller.start()
    # The generator has to be driven from the worker thread too -- it shares
    # the instrument -- so there is no way to set it up from out here.
    with qtbot.waitSignal(controller.worker.generatorChanged, timeout=10000):
        controller.set_generator(GeneratorSettings(enabled=True, frequency_hz=1000.0))
    yield controller, blocker.args[0]
    controller.set_generator(GeneratorSettings(enabled=False))
    controller.shutdown()


def test_the_instrument_opens_on_the_worker_thread(live):
    controller, info = live
    assert info.revision.startswith("BS")
    low, high = info.widest_window_v
    assert low < 0 < high, "the widest window should straddle ground"
    scope = controller.worker.scope
    assert scope is not None
    # The serial handle belongs to the worker thread, not this one.
    assert controller.thread.isRunning()


def test_opening_imposes_the_generator_state_rather_than_assuming_it(
    qtbot, port, loopback_channel
):
    """A previous session can leave the generator running; the panel would lie.

    Register state is volatile RAM that survives a host reconnect. Reported
    from the bench: a square wave on channel A with the output switched off and
    the shape control reading "Sine". See JOURNAL C-17.
    """
    import numpy as np

    from bitscope.scope import Scope

    # Leave the instrument generating, the way a previous session would.
    leaver = Scope(port) if port else Scope.discover()
    leaver.generate(1000.0)
    leaver.vm.close()  # close the link WITHOUT stopping the generator

    settings = AcquisitionSettings(
        channels=(loopback_channel,), duration_s=4e-3, samples=1000, timeout_s=0.1
    )
    controller = AcquisitionController(AcquisitionWorker(port=port, settings=settings))
    try:
        with qtbot.waitSignal(controller.worker.opened, timeout=10000):
            controller.start()
        with qtbot.waitSignal(controller.worker.traceReady, timeout=10000) as blocker:
            controller.single()
        trace = blocker.args[0][loopback_channel]
        assert trace.peak_to_peak_v < 0.1, (
            f"{trace.peak_to_peak_v:.3f} V p-p on the jumpered channel: the "
            "generator was left running by the previous session and this one "
            "did not impose its own state"
        )
        assert np.ptp(trace.counts) < 6553, "still generating"
    finally:
        controller.shutdown()


def test_a_single_capture_comes_back_through_the_signal(live, qtbot):
    controller, _ = live
    with qtbot.waitSignal(controller.worker.traceReady, timeout=10000) as blocker:
        controller.single()
    traces = blocker.args[0]
    assert len(traces.channels) == 1
    trace = traces[traces.channels[0]]
    assert len(trace) > 0
    assert trace.seconds[0] < 0 <= trace.seconds[-1], "the trigger should sit inside"


def test_a_bare_callable_receives_on_the_worker_thread(live, qtbot):
    """Why the view has to be a QObject, demonstrated rather than assumed.

    Qt picks the connection type from the *receiver*. A QObject receiver living
    on the GUI thread gets a queued connection, which is what makes
    ``traceReady -> ScopeView.show_traces`` safe. A bare callable has no
    receiver to place, so Qt connects it directly and runs it on the thread
    that emitted --- the worker. Anything connected that way must be as
    thread-safe as if it had been written inside the worker itself.
    """
    controller, _ = live
    seen: list[int] = []
    controller.worker.traceReady.connect(lambda _t: seen.append(threading.get_ident()))
    with qtbot.waitSignal(controller.worker.traceReady, timeout=10000):
        controller.single()
    assert seen and all(ident != threading.get_ident() for ident in seen), (
        "a bare callable is connected directly and should have run on the worker "
        "thread; if this ever changes, the reasoning above needs revisiting"
    )
    assert controller.worker.statistics.captures == 1


def test_a_qobject_receiver_is_given_the_trace_on_the_gui_thread(live, qtbot):
    """The other half: this is the path ScopeView actually uses."""
    from PySide6.QtCore import QObject, Slot

    class Receiver(QObject):
        def __init__(self):
            super().__init__()
            self.threads: list[int] = []

        @Slot(object)
        def take(self, _traces):
            self.threads.append(threading.get_ident())

    controller, _ = live
    receiver = Receiver()
    controller.worker.traceReady.connect(receiver.take)
    with qtbot.waitSignal(controller.worker.traceReady, timeout=10000):
        controller.single()
    qtbot.waitUntil(lambda: bool(receiver.threads), timeout=5000)
    assert receiver.threads == [threading.get_ident()]


def test_a_free_run_reaches_a_sane_rate(live, qtbot):
    """Also a regression guard on throughput: M0 measured 14 captures/s."""
    controller, _ = live
    controller.run()
    qtbot.waitUntil(lambda: controller.worker.statistics.captures >= 12, timeout=15000)
    controller.stop()
    qtbot.waitUntil(lambda: not controller.worker.running, timeout=5000)
    assert controller.worker.statistics.errors == 0


def test_switching_to_both_channels_mid_run_keeps_them_straight(live, qtbot, loopback_channel):
    """The C-13 interleave fix, exercised the way the GUI will hit it.

    Switching channel count at run time is exactly the single-to-dual
    transition that transposed the two channels, so the path the GUI uses is
    worth testing rather than assuming.
    """
    controller, _ = live
    other = "B" if loopback_channel == "A" else "A"
    controller.run()
    qtbot.waitUntil(lambda: controller.worker.statistics.captures >= 3, timeout=15000)

    controller.configure(controller.worker.settings.replace(channels=("A", "B")))
    received: list[object] = []
    controller.worker.traceReady.connect(received.append)
    qtbot.waitUntil(lambda: sum(len(t.channels) == 2 for t in received) >= 5, timeout=20000)
    controller.stop()
    qtbot.waitUntil(lambda: not controller.worker.running, timeout=5000)

    dual = [t for t in received if len(t.channels) == 2]
    wrong = [t for t in dual if t[other].peak_to_peak_v > t[loopback_channel].peak_to_peak_v]
    assert not wrong, (
        f"{len(wrong)} of {len(dual)} dual-channel captures put the signal on "
        f"{other}; the generator is jumpered to {loopback_channel}"
    )
