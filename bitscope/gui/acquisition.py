"""The acquisition worker: the only thread that touches the instrument.

D-0008 chose a synchronous core and said that if a Qt GUI ever materialised, the
sync core should be wrapped in a worker thread rather than having asyncio
retrofitted through the stack. This module is that wrapper.

The threading contract
----------------------
Three rules, each of which has a test:

1. The :class:`~bitscope.scope.Scope` is **constructed inside the worker
   thread**, never handed across one. A pyserial handle opened on one thread and
   used from another is a bug waiting for a deadline to expose it.
2. The GUI thread never touches :class:`~bitscope.scope.Scope`,
   :class:`~bitscope.vm.VirtualMachine` or
   :class:`~bitscope.transport.Transport`. It sends settings and receives
   traces, both through signals.
3. Free-running re-arms through ``QTimer.singleShot(0, ...)`` rather than a
   ``while`` loop. A loop would starve the worker's event queue, so
   :meth:`AcquisitionWorker.configure` and :meth:`AcquisitionWorker.stop` could
   not be delivered until the run finished --- which, for a free run, is never.

Acquisition rate and display rate are deliberately not coupled. The worker
captures as fast as the instrument allows and emits every trace; throttling to
something an eye can follow is the view's job.
"""

from __future__ import annotations

from dataclasses import dataclass
from dataclasses import replace as dataclass_replace
from typing import TYPE_CHECKING

from PySide6.QtCore import QObject, Qt, QThread, QTimer, Signal, Slot

from bitscope.errors import BitScopeError
from bitscope.generator import Waveform
from bitscope.scope import NoDeviceError, Scope

if TYPE_CHECKING:
    from collections.abc import Callable

    from bitscope.scope import TraceSet


@dataclass(frozen=True)
class AcquisitionSettings:
    """What to capture. Immutable, so it can cross a thread boundary safely.

    Parameters
    ----------
    channels : tuple of str
        Analog channels to capture. Capturing both halves the samples and the
        rate available to each.
    duration_s : float
        Capture window in seconds.
    samples : int
        Requested sample count.
    volts : tuple of float or None
        Input window as ``(low, high)``. ``None`` selects the widest available.
    trigger : str or None
        Channel to trigger on. ``None`` uses the first captured channel.
    trigger_level_v : float or None
        Threshold in volts. ``None`` uses the middle of the window.
    trigger_falling : bool
        Trigger on a falling edge rather than a rising one.
    trigger_position : float
        Fraction of the window captured before the trigger.
    timeout_s : float or None
        Capture anyway after this long without a trigger. ``None`` waits
        indefinitely --- which, in a GUI, means the stop button stops working,
        so prefer a finite value here.
    """

    channels: tuple[str, ...] = ("A",)
    duration_s: float = 1e-3
    samples: int = 1000
    volts: tuple[float, float] | None = None
    trigger: str | None = None
    trigger_level_v: float | None = None
    trigger_falling: bool = False
    trigger_position: float = 0.25
    timeout_s: float | None = 0.1

    def replace(self, **changes: object) -> AcquisitionSettings:
        """Return a copy with some fields changed.

        Parameters
        ----------
        **changes
            Field values to override.

        Returns
        -------
        AcquisitionSettings
        """
        return dataclass_replace(self, **changes)

    def as_capture_kwargs(self) -> dict[str, object]:
        """Return these settings as keyword arguments for ``Scope.capture``."""
        return {
            "channels": self.channels,
            "duration_s": self.duration_s,
            "samples": self.samples,
            "volts": self.volts,
            "trigger": self.trigger,
            "trigger_level_v": self.trigger_level_v,
            "trigger_falling": self.trigger_falling,
            "trigger_position": self.trigger_position,
            "timeout_s": self.timeout_s,
        }


@dataclass(frozen=True)
class InstrumentInfo:
    """What the GUI needs to know about the attached device to bound its controls.

    Emitted once, when the instrument opens. The GUI thread cannot ask the
    :class:`~bitscope.scope.Scope` itself --- it is owned by the worker --- so
    everything the controls need to size themselves has to come across in one
    message.

    Parameters
    ----------
    revision : str
        Revision string the device reports.
    port : str
        Device node it was opened on.
    widest_window_v : tuple of float
        The largest input window the device can select, as ``(low, high)``.
    volts_are_absolute, seconds_are_absolute : bool
        Whether each axis is traceable to a reference.
    serial : str or None
        The attached unit's serial number, or ``None`` if it could not be read.
    unit_label : str
        The unit's name from the units file, else its serial, else
        ``"unidentified"``.
    """

    revision: str
    port: str
    widest_window_v: tuple[float, float]
    volts_are_absolute: bool = False
    seconds_are_absolute: bool = False
    serial: str | None = None
    unit_label: str = "unidentified"


@dataclass(frozen=True)
class GeneratorSettings:
    """What the built-in waveform generator should be doing.

    Parameters
    ----------
    enabled : bool
        Whether to drive the output pin at all.
    frequency_hz : float
        Requested frequency. The device produces a nearby one; the worker
        reports which through ``generatorChanged``.
    waveform : Waveform
        Built-in shape.
    low_v, high_v : float
        Output range. The generator is unipolar and cannot swing below ground.
    """

    enabled: bool = False
    frequency_hz: float = 1000.0
    waveform: Waveform = Waveform.SINE
    low_v: float = 0.0
    high_v: float = 3.3

    def replace(self, **changes: object) -> GeneratorSettings:
        """Return a copy with some fields changed."""
        return dataclass_replace(self, **changes)


@dataclass
class AcquisitionStatistics:
    """Counters the worker keeps so the UI can show what is actually happening.

    Parameters
    ----------
    captures : int
        Traces emitted since the worker started.
    errors : int
        Captures that raised.
    timeouts : int
        Captures that returned without having triggered.
    """

    captures: int = 0
    errors: int = 0
    timeouts: int = 0

    def reset(self) -> None:
        """Zero every counter."""
        self.captures = self.errors = self.timeouts = 0


class AcquisitionWorker(QObject):
    """Owns the instrument and captures from it, on its own thread.

    Do not construct the :class:`~bitscope.scope.Scope` yourself and pass it in;
    that would defeat the point. Pass a *port*, or a factory if you are testing.

    Parameters
    ----------
    port : str, optional
        Device node. ``None`` discovers one.
    settings : AcquisitionSettings, optional
        Initial capture settings.
    scope_factory : callable, optional
        Returns the object to drive. Called **on the worker thread** during
        :meth:`start`. Chiefly for tests, which pass a factory building a
        ``Scope`` over a fake transport; the default opens the real device.
    serial : str, optional
        Serial number of the unit to open, for choosing among several. Not
        combinable with ``port``; :class:`~bitscope.scope.Scope` refuses that.

    Attributes
    ----------
    opened : Signal
        ``(InstrumentInfo)`` once the instrument is open. Carries everything
        the controls need to bound themselves, because the GUI thread cannot
        interrogate the instrument itself.
    traceReady : Signal
        ``(object)`` --- a :class:`~bitscope.scope.TraceSet` per capture.
    failed : Signal
        ``(str)`` --- a human-readable message. Acquisition stops.
    finished : Signal
        Emitted once, after the instrument is closed.
    runningChanged : Signal
        ``(bool)`` --- whether a free run is in progress.
    generatorChanged : Signal
        ``(GeneratorSettings)`` --- what the generator is actually doing, with
        ``frequency_hz`` set to the frequency the device settled on rather than
        the one that was asked for.
    """

    opened = Signal(object)
    traceReady = Signal(object)
    failed = Signal(str)
    finished = Signal()
    runningChanged = Signal(bool)
    generatorChanged = Signal(object)

    def __init__(
        self,
        port: str | None = None,
        settings: AcquisitionSettings | None = None,
        scope_factory: Callable[[], Scope] | None = None,
        serial: str | None = None,
    ):
        super().__init__()
        self._port = port
        self._serial = serial
        self._settings = settings or AcquisitionSettings()
        self._scope_factory = scope_factory
        self._scope: Scope | None = None
        self._running = False
        self._closing = False
        # Created in start(), because a QTimer belongs to the thread that
        # constructs it and this object is constructed on the GUI thread.
        self._rearm: QTimer | None = None
        self._teardown: QTimer | None = None
        self.statistics = AcquisitionStatistics()
        self._generator = GeneratorSettings()

    # -- properties --------------------------------------------------------

    @property
    def settings(self) -> AcquisitionSettings:
        """The settings in force. Change them with :meth:`configure`."""
        return self._settings

    @property
    def running(self) -> bool:
        """Whether a free run is in progress."""
        return self._running

    @property
    def scope(self) -> Scope | None:
        """The instrument, or ``None`` before :meth:`start`.

        For tests and diagnostics. **Not** for the GUI thread to touch.
        """
        return self._scope

    # -- lifecycle, all on the worker thread -------------------------------

    @Slot()
    def start(self) -> None:
        """Open the instrument. Connect this to the thread's ``started`` signal.

        Runs on the worker thread, which is the whole point: the serial handle
        is created by the thread that will use it.
        """
        # Owned timers rather than QTimer.singleShot. A singleShot timer is
        # parented to nothing and survives until it fires; one still pending
        # when the thread exits is destroyed later from another thread, which
        # Qt reports as "Timers cannot be stopped from another thread". These
        # can be stopped deterministically in shutdown().
        self._rearm = QTimer(self)
        self._rearm.setSingleShot(True)
        self._rearm.setInterval(0)
        self._rearm.timeout.connect(self._free_run_step)
        self._teardown = QTimer(self)
        self._teardown.setSingleShot(True)
        self._teardown.setInterval(0)
        self._teardown.timeout.connect(self.shutdown)

        try:
            self._scope = (
                self._scope_factory()
                if self._scope_factory is not None
                else Scope(self._port, serial=self._serial)
            )
        except (BitScopeError, NoDeviceError, OSError) as exc:
            self.failed.emit(f"could not open the instrument: {exc}")
            # Tear down through the event loop, not from here. start() runs
            # from the thread's `started` signal, which fires *before* exec()
            # begins; emitting finished() now would quit a loop that has not
            # started and delete this object while its own method is still on
            # the stack. Both are crashes, and neither looks like one.
            self._teardown.start()
            return
        # Impose the generator state this session claims, rather than assuming
        # it. Register state is volatile RAM that survives a host reconnect --
        # only a USB power cycle clears it -- so a previous session can leave
        # the generator driving a waveform while the panel reads "Output off".
        # Reported from the bench: a square wave appeared on channel A with the
        # generator switched off and the shape control reading "Sine". This is
        # the same rule the driver states for registers generally (JOURNAL
        # C-8): never infer a known state, write it.
        self.set_generator(self._generator)
        self.opened.emit(
            InstrumentInfo(
                revision=self._scope.revision,
                port=self._scope.port,
                widest_window_v=self._scope.widest_window_v,
                volts_are_absolute=self._scope.volts_are_absolute,
                seconds_are_absolute=self._scope.seconds_are_absolute,
                serial=self._scope.serial,
                unit_label=self._scope.unit_label,
            )
        )

    @Slot()
    def shutdown(self) -> None:
        """Stop acquiring, close the instrument and emit :attr:`finished`."""
        self._closing = True
        self._set_running(False)
        for timer in (self._rearm, self._teardown):
            if timer is not None:
                timer.stop()
        scope, self._scope = self._scope, None
        if scope is not None:
            try:
                scope.close()
            except (BitScopeError, OSError) as exc:  # pragma: no cover - rare
                self.failed.emit(f"error while closing: {exc}")
        self.finished.emit()

    # -- control, called from the GUI thread via queued connections --------

    @Slot(object)
    def configure(self, settings: AcquisitionSettings) -> None:
        """Replace the capture settings.

        Takes effect on the next capture. Deliverable mid-run precisely because
        the free run re-arms through the event loop rather than spinning.

        Parameters
        ----------
        settings : AcquisitionSettings
        """
        self._settings = settings

    @Slot()
    def single(self) -> None:
        """Capture once and emit the result."""
        if self._scope is None:
            self.failed.emit("no instrument is open")
            return
        self._capture_once()

    @Slot()
    def run(self) -> None:
        """Begin free-running. Captures until :meth:`stop` or a failure."""
        if self._scope is None:
            self.failed.emit("no instrument is open")
            return
        if self._running:
            return
        self._set_running(True)
        self._arm()

    @Slot()
    def stop(self) -> None:
        """Stop free-running. The capture in flight finishes first."""
        self._set_running(False)

    @Slot(object)
    def set_generator(self, settings: GeneratorSettings) -> None:
        """Drive the built-in waveform generator.

        The generator shares the instrument with capture, so like everything
        else it has to be driven from this thread.

        Parameters
        ----------
        settings : GeneratorSettings
            What the generator should do. ``enabled=False`` stops it.
        """
        if self._scope is None:
            self.failed.emit("no instrument is open")
            return
        try:
            if not settings.enabled:
                self._scope.stop_generator()
                self._generator = settings
                self.generatorChanged.emit(settings)
                return
            plan = self._scope.generate(
                settings.frequency_hz,
                waveform=settings.waveform,
                low_v=settings.low_v,
                high_v=settings.high_v,
            )
        except (BitScopeError, OSError) as exc:
            self.failed.emit(f"generator failed: {exc}")
            return
        # Report what the device settled on, not what was asked for: the
        # wavetable length quantises the frequency, sometimes visibly.
        self._generator = settings.replace(frequency_hz=plan.actual_frequency_hz)
        self.generatorChanged.emit(self._generator)

    @property
    def generator(self) -> GeneratorSettings:
        """What the generator was last asked to do, as the device resolved it."""
        return self._generator

    # -- internals ---------------------------------------------------------

    def _set_running(self, value: bool) -> None:
        if value != self._running:
            self._running = value
            self.runningChanged.emit(value)

    def _arm(self) -> None:
        """Queue the next capture behind anything already waiting.

        A zero-delay timer, not a loop: control slots queued by the GUI thread
        are delivered between captures instead of waiting out the run.
        """
        if self._running and not self._closing and self._rearm is not None:
            self._rearm.start()

    @Slot()
    def _free_run_step(self) -> None:
        if not self._running or self._closing or self._scope is None:
            return
        if self._capture_once():
            self._arm()

    def _capture_once(self) -> bool:
        """Capture once, emit it, and report whether to keep going."""
        if self._scope is None:
            return False
        try:
            traces: TraceSet = self._scope.capture(**self._settings.as_capture_kwargs())
        except (BitScopeError, OSError) as exc:
            self.statistics.errors += 1
            self._set_running(False)
            self.failed.emit(f"capture failed: {exc}")
            return False
        self.statistics.captures += 1
        if not all(traces[name].triggered for name in traces.channels):
            self.statistics.timeouts += 1
        self.traceReady.emit(traces)
        return True


class AcquisitionController(QObject):
    """Owns the worker's thread and wires it up, from the GUI thread.

    The class exists so a widget does not have to remember the order of
    ``moveToThread``, signal connection and thread start --- getting that order
    wrong produces a worker whose slots silently run on the GUI thread, which
    looks like it works right up until the serial port misbehaves.

    Control travels by **signal**, never by ``QMetaObject.invokeMethod``. The
    string form looks equivalent and is not: it resolves the slot by name at
    run time, so a rename or a signature it cannot marshal fails silently,
    returning ``False`` and delivering nothing. That failure mode cost an
    afternoon here --- ``shutdown`` never arrived, the thread never quit, and
    the symptom was a segfault in an unrelated event loop. A signal connection
    is checked when it is made and Qt chooses the queued delivery itself.

    Parameters
    ----------
    worker : AcquisitionWorker
        The worker to run. Must not have been moved to a thread already.
    parent : QObject, optional
        Parent object.

    Attributes
    ----------
    thread : QThread
        The thread the worker runs on.
    """

    _configureRequested = Signal(object)
    _singleRequested = Signal()
    _runRequested = Signal()
    _stopRequested = Signal()
    _shutdownRequested = Signal()
    _generatorRequested = Signal(object)

    def __init__(self, worker: AcquisitionWorker, parent: QObject | None = None):
        super().__init__(parent)
        self.worker = worker
        # Parented to the controller so the QThread cannot be collected while
        # the worker still has affinity to it.
        self.thread = QThread(self)
        worker.moveToThread(self.thread)

        self.thread.started.connect(worker.start)
        # Direct, deliberately. The QThread object lives on *this* thread, so a
        # queued connection would post quit() to this thread's event loop --
        # which shutdown() is blocking inside thread.wait(). The thread would
        # never quit, wait() would time out, and terminate() would follow.
        # QThread.quit() is thread-safe, so calling it from the worker is fine.
        self.worker.finished.connect(self.thread.quit, Qt.ConnectionType.DirectConnection)
        # Destroy the worker once its thread has stopped. Leaving it alive with
        # affinity to a dead thread is what turns a tidy shutdown into a crash
        # the next time events are processed.
        self.thread.finished.connect(worker.deleteLater)

        self._configureRequested.connect(worker.configure)
        self._singleRequested.connect(worker.single)
        self._runRequested.connect(worker.run)
        self._stopRequested.connect(worker.stop)
        self._shutdownRequested.connect(worker.shutdown)
        self._generatorRequested.connect(worker.set_generator)

    def start(self) -> None:
        """Start the thread, which opens the instrument."""
        self.thread.start()

    def configure(self, settings: AcquisitionSettings) -> None:
        """Send new capture settings to the worker."""
        self._configureRequested.emit(settings)

    def single(self) -> None:
        """Ask the worker for one capture."""
        self._singleRequested.emit()

    def run(self) -> None:
        """Ask the worker to start free-running."""
        self._runRequested.emit()

    def stop(self) -> None:
        """Ask the worker to stop free-running."""
        self._stopRequested.emit()

    def set_generator(self, settings: GeneratorSettings) -> None:
        """Tell the worker what the generator should be doing."""
        self._generatorRequested.emit(settings)

    def shutdown(self, timeout_ms: int = 5000) -> bool:
        """Close the instrument and stop the thread, waiting for it to finish.

        Parameters
        ----------
        timeout_ms : int
            How long to wait for the thread to exit.

        Returns
        -------
        bool
            Whether the thread finished within the timeout.
        """
        if not self.thread.isRunning():
            return True
        self._shutdownRequested.emit()
        finished = self.thread.wait(timeout_ms)
        if not finished:  # pragma: no cover - only on a wedged device
            self.thread.terminate()
            self.thread.wait()
        return finished
