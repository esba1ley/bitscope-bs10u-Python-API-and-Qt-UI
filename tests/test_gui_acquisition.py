"""The acquisition worker's threading contract.

These run with no instrument attached: the worker takes a ``scope_factory``, so
a stand-in that records which thread called it exercises the contract exactly
where it matters. What is being tested is *which thread does what*, not whether
the driver can talk to hardware --- that is the hardware tier's job.
"""

from __future__ import annotations

import threading
from types import SimpleNamespace

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QThread

from bitscope.errors import BitScopeError
from bitscope.gui.acquisition import (
    AcquisitionController,
    AcquisitionSettings,
    AcquisitionWorker,
    GeneratorSettings,
)

pytestmark = pytest.mark.gui


class FakeTraceSet:
    """Enough of a TraceSet for the worker: channel names and triggered-ness."""

    def __init__(self, channels=("A",), triggered=True):
        self.channels = list(channels)
        self._triggered = triggered

    def __getitem__(self, name):
        """Return a stand-in trace for one channel."""
        return type("FakeTrace", (), {"triggered": self._triggered})()


class FakeCalibration:
    """Just the attribute InstrumentInfo reads.

    Deliberately ``True`` where :class:`FakeScope` is ``False``. The two answer
    different questions --- the shared converter's scale against a reference,
    versus that *and* every channel's own gain (D-0022) --- and they were both
    ``False`` while the worker read the wrong one, so nothing failed. Keep them
    disagreeing, or the assertion below stops discriminating.
    """

    is_absolute = True


class FakeScope:
    """Records the thread it was built and used on, and how it was called."""

    widest_window_v = (-5.22, 8.03)
    calibration = FakeCalibration()
    #: The device-level answer, which is what the worker must report. It
    #: disagrees with ``calibration.is_absolute`` on purpose; see there.
    volts_are_absolute = False
    seconds_are_absolute = False
    serial = "BSTEST01"
    unit_label = "bench unit"

    def __init__(self, failures=0, channels=("A",), triggered=True):
        self.built_on = threading.get_ident()
        self.built_on_qthread = QThread.currentThread()
        self.captured_on: list[int] = []
        self.calls: list[dict] = []
        self.generator_calls: list[dict] = []
        self.generator_stops = 0
        self.closed_on: int | None = None
        self.revision = "BS001003"
        self.port = "/dev/fake"
        self._failures = failures
        self._channels = channels
        self._triggered = triggered

    def capture(self, **kwargs):
        self.captured_on.append(threading.get_ident())
        self.calls.append(kwargs)
        if self._failures > 0:
            self._failures -= 1
            raise BitScopeError("synthetic capture failure")
        return FakeTraceSet(kwargs.get("channels", self._channels), self._triggered)

    def generate(self, frequency_hz, **kwargs):
        self.generator_calls.append({"frequency_hz": frequency_hz, **kwargs})
        return SimpleNamespace(actual_frequency_hz=frequency_hz)

    def stop_generator(self):
        self.generator_stops += 1

    def close(self):
        self.closed_on = threading.get_ident()


@pytest.fixture
def controllers(qtbot):
    """Build controllers that are always shut down before they are collected.

    Every controller in this module goes through here. A controller dropped
    while its QThread is still alive takes the interpreter down with it, and
    the crash lands in whichever test happens to run next --- so ownership is
    the fixture's job, not each test's.
    """
    made: list[AcquisitionController] = []

    def build(factory, wait_for_open=True):
        worker = AcquisitionWorker(scope_factory=factory)
        controller = AcquisitionController(worker)
        made.append(controller)
        controller.opened_info = None
        if wait_for_open:
            with qtbot.waitSignal(worker.opened, timeout=5000) as blocker:
                controller.start()
            controller.opened_info = blocker.args[0]
        return controller

    yield build
    for controller in made:
        controller.shutdown()


@pytest.fixture
def harness(controllers):
    """Yield a builder returning a started controller and the scope it built."""
    built: list[FakeScope] = []

    def start(**kwargs):
        def factory():
            built.append(FakeScope(**kwargs))
            return built[-1]

        controller = controllers(factory)
        return controller, built[-1]

    return start


def test_opening_reports_what_the_controls_need(harness, qtbot):
    """The GUI thread cannot interrogate the instrument, so this is its only look."""
    controller, _scope = harness()
    info = controller.opened_info
    assert info.revision == "BS001003"
    assert info.widest_window_v == (-5.22, 8.03)
    assert info.volts_are_absolute is False
    assert info.seconds_are_absolute is False


def test_opening_imposes_the_generator_state_rather_than_assuming_it(harness):
    """Register state survives a host reconnect, so "off" has to be written.

    Reported from the bench: the application came up showing "Output off" with
    the shape control reading "Sine", while the device drove the triangle wave
    a previous session had commanded. See JOURNAL C-17.
    """
    _controller, scope = harness()
    assert scope.generator_stops == 1, (
        "opening did not impose a generator state; the panel would show "
        "whatever it defaults to while the device does whatever it was last told"
    )


def test_the_scope_is_built_on_the_worker_thread_not_the_caller_s(harness):
    """Rule 1 of the contract: the serial handle is made where it is used."""
    controller, scope = harness()
    assert scope.built_on != threading.get_ident(), (
        "the Scope was constructed on the test's thread; a pyserial handle must "
        "be created by the thread that will use it"
    )
    # QThread.currentThreadId() is static -- calling it here would report the
    # test's own thread. Compare the object the factory actually ran on.
    assert scope.built_on_qthread is controller.thread


def test_captures_run_on_the_worker_thread(harness, qtbot):
    controller, scope = harness()
    with qtbot.waitSignal(controller.worker.traceReady, timeout=5000):
        controller.single()
    assert scope.captured_on
    assert all(ident != threading.get_ident() for ident in scope.captured_on)


def test_a_single_capture_emits_exactly_one_trace(harness, qtbot):
    controller, scope = harness()
    with qtbot.waitSignal(controller.worker.traceReady, timeout=5000):
        controller.single()
    qtbot.wait(120)
    assert len(scope.captured_on) == 1
    assert controller.worker.statistics.captures == 1
    assert not controller.worker.running


def test_a_free_run_keeps_capturing_until_stopped(harness, qtbot):
    controller, scope = harness()
    with qtbot.waitSignal(controller.worker.runningChanged, timeout=5000):
        controller.run()
    qtbot.waitUntil(lambda: len(scope.captured_on) >= 5, timeout=5000)
    controller.stop()
    qtbot.waitUntil(lambda: not controller.worker.running, timeout=5000)
    settled = len(scope.captured_on)
    qtbot.wait(150)
    assert len(scope.captured_on) - settled <= 1, (
        "captures continued after stop; at most the one in flight may finish"
    )


def test_settings_reach_the_worker_mid_run(harness, qtbot):
    """Rule 3: re-arming through the event loop is what makes this possible.

    A ``while`` loop in the worker would starve its event queue and this
    ``configure`` would not be seen until the run ended --- that is, never.
    """
    controller, scope = harness()
    controller.run()
    qtbot.waitUntil(lambda: len(scope.calls) >= 3, timeout=5000)
    controller.configure(AcquisitionSettings(channels=("A", "B"), samples=4242))
    qtbot.waitUntil(
        lambda: any(call.get("samples") == 4242 for call in scope.calls), timeout=5000
    )
    controller.stop()
    qtbot.waitUntil(lambda: not controller.worker.running, timeout=5000)
    changed = next(call for call in scope.calls if call.get("samples") == 4242)
    assert changed["channels"] == ("A", "B")


def test_stop_is_delivered_mid_run(harness, qtbot):
    controller, scope = harness()
    controller.run()
    qtbot.waitUntil(lambda: len(scope.captured_on) >= 3, timeout=5000)
    with qtbot.waitSignal(controller.worker.runningChanged, timeout=5000) as blocker:
        controller.stop()
    assert blocker.args == [False]


def test_a_capture_failure_stops_the_run_and_reports_it(harness, qtbot):
    controller, _scope = harness(failures=1)
    with qtbot.waitSignal(controller.worker.failed, timeout=5000) as blocker:
        controller.run()
    assert "synthetic capture failure" in blocker.args[0]
    qtbot.waitUntil(lambda: not controller.worker.running, timeout=5000)
    assert controller.worker.statistics.errors == 1


def test_an_untriggered_capture_is_counted_but_still_emitted(harness, qtbot):
    controller, _scope = harness(triggered=False)
    with qtbot.waitSignal(controller.worker.traceReady, timeout=5000):
        controller.single()
    assert controller.worker.statistics.timeouts == 1
    assert controller.worker.statistics.captures == 1


def test_the_instrument_is_closed_on_the_worker_thread(harness):
    """Rule 1 again, at the other end: the handle must not be closed elsewhere."""
    controller, scope = harness()

    assert controller.shutdown()
    assert scope.closed_on is not None, "the instrument was never closed"
    assert scope.closed_on != threading.get_ident()
    assert scope.closed_on == scope.built_on, (
        "closed on a different thread from the one that opened it"
    )


def test_opening_a_missing_instrument_reports_rather_than_raising(controllers, qtbot):
    def explode():
        raise BitScopeError("no such port")

    controller = controllers(explode, wait_for_open=False)
    with qtbot.waitSignal(controller.worker.failed, timeout=5000) as blocker:
        controller.start()
    assert "no such port" in blocker.args[0]


def test_shutdown_is_idempotent_and_safe_before_start(controllers):
    controller = controllers(FakeScope, wait_for_open=False)
    assert controller.shutdown() is True, "shutting down before start must be a no-op"
    controller.start()
    assert controller.shutdown() is True
    assert controller.shutdown() is True


def test_the_worker_lives_on_its_own_thread(controllers):
    controller = controllers(FakeScope)
    assert controller.worker.thread() is controller.thread
    assert controller.worker.thread() is not QThread.currentThread()


class TestGeneratorControl:
    """Driving the AWG, which shares the instrument with capture."""

    def test_enabling_passes_the_shape_and_range_through(self, harness, qtbot):
        from bitscope.generator import Waveform

        controller, scope = harness()
        wanted = GeneratorSettings(
            enabled=True,
            frequency_hz=2500.0,
            waveform=Waveform.SQUARE,
            low_v=0.5,
            high_v=2.5,
        )
        with qtbot.waitSignal(controller.worker.generatorChanged, timeout=5000):
            controller.set_generator(wanted)
        call = scope.generator_calls[-1]
        assert call["frequency_hz"] == 2500.0
        assert call["waveform"] is Waveform.SQUARE
        assert (call["low_v"], call["high_v"]) == (0.5, 2.5)

    def test_the_frequency_reported_back_is_the_device_s(self, harness, qtbot):
        controller, _scope = harness()
        with qtbot.waitSignal(controller.worker.generatorChanged, timeout=5000) as blocker:
            controller.set_generator(GeneratorSettings(enabled=True, frequency_hz=1234.0))
        assert blocker.args[0].frequency_hz == 1234.0
        assert blocker.args[0].enabled is True

    def test_disabling_stops_the_generator(self, harness, qtbot):
        controller, scope = harness()
        before = scope.generator_stops
        with qtbot.waitSignal(controller.worker.generatorChanged, timeout=5000) as blocker:
            controller.set_generator(GeneratorSettings(enabled=False))
        assert scope.generator_stops == before + 1
        assert blocker.args[0].enabled is False


class TestSettings:
    """AcquisitionSettings is a value object that crosses a thread boundary."""

    def test_replace_leaves_the_original_alone(self):
        original = AcquisitionSettings()
        changed = original.replace(samples=99)
        assert changed.samples == 99
        assert original.samples != 99

    def test_capture_kwargs_match_the_scope_api(self):
        """A typo here would surface only at runtime, on hardware."""
        import inspect

        from bitscope.scope import Scope

        accepted = set(inspect.signature(Scope.capture).parameters) - {"self"}
        assert set(AcquisitionSettings().as_capture_kwargs()) <= accepted


def test_opening_reports_which_unit_it_is(harness):
    controller, _scope = harness()
    assert controller.opened_info.serial == "BSTEST01"
    assert controller.opened_info.unit_label == "bench unit"


def test_serial_reaches_the_scope_constructor(monkeypatch, qtbot):
    seen = {}

    def fake_scope(port=None, *, serial=None):
        seen.update(port=port, serial=serial)
        raise BitScopeError("stop here")

    monkeypatch.setattr("bitscope.gui.acquisition.Scope", fake_scope)
    controller = AcquisitionController(AcquisitionWorker(serial="BSX"))
    try:
        with qtbot.waitSignal(controller.worker.failed, timeout=5000):
            controller.start()
    finally:
        controller.shutdown()
    assert seen == {"port": None, "serial": "BSX"}


def test_an_ambiguous_device_error_reaches_failed_with_both_serials(controllers, qtbot):
    from bitscope import AmbiguousDeviceError

    def explode():
        raise AmbiguousDeviceError("two BitScopes attached: /dev/a (S1), /dev/b (S2)")

    controller = controllers(explode, wait_for_open=False)
    with qtbot.waitSignal(controller.worker.failed, timeout=5000) as blocker:
        controller.start()
    assert "S1" in blocker.args[0]
    assert "S2" in blocker.args[0]
