"""Shared fixtures.

The protocol tier runs entirely against :class:`~bitscope.transport.FakeLink`,
including replays of byte transcripts actually recorded from a BS10U. The
hardware tier is opt-in via ``-m hardware``.
"""

from __future__ import annotations

import ast
import itertools
import pathlib
from collections.abc import Mapping, Sequence

import pytest

from bitscope.capture import (
    TraceStatus,
    _configure_registers,
    _dump_registers,
    plan_capture,
)
from bitscope.models import DeviceModel, identify
from bitscope.transport import FakeLink, Transport
from bitscope.units import load_units, resolve_model
from bitscope.vm import VirtualMachine, encode_writes

FIXTURES = pathlib.Path(__file__).parent / "fixtures"
REPO = pathlib.Path(__file__).parent.parent

#: Device node for the hardware tier. ``None`` means choose by --serial or
#: discovery; no unit is ever assumed.
DEFAULT_PORT = None


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--port",
        action="store",
        default=DEFAULT_PORT,
        help="serial device node for hardware-in-the-loop tests",
    )
    parser.addoption(
        "--serial",
        action="store",
        default=None,
        help="FTDI serial of the unit for hardware tests (used when --port is not given)",
    )
    parser.addoption(
        "--expect-absolute",
        action="store",
        default=None,
        choices=("yes", "no"),
        help=(
            "assert every absolute flag of the attached unit (converter, clock, and "
            "each channel's volts) reads as given: 'yes' with BITSCOPE_UNITS pointing "
            "at bench/units.yaml, 'no' when no units file applies to the unit -- "
            "unsetting BITSCOPE_UNITS is not enough if the default "
            "~/.config/bitscope/units.yaml exists; omitted, the flags are checked "
            "against the units file only"
        ),
    )
    parser.addoption(
        "--loopback-channel",
        action="store",
        default="A",
        choices=("A", "B"),
        help="analog channel the generator output is jumpered to",
    )
    parser.addoption(
        "--logic-bench",
        action="store_true",
        default=False,
        help=(
            "the Phase 9 logic bench is wired: generator through 1 kohm to L0, "
            "+3.3 V through 1 kohm each to L1 and L6, every other L input open"
        ),
    )
    parser.addoption(
        "--uart-bench",
        action="store",
        default=None,
        metavar="UNO_PORT",
        help=(
            "serial port of an Uno running bench/arduino/uart_burst, its D1 (TX) "
            "through 1 kohm to L4 and its GND to the BitScope's"
        ),
    )
    parser.addoption(
        "--mixed-bench",
        action="store_true",
        default=False,
        help=(
            "the mixed bench: the loopback on A, the logic and UART benches, and "
            "the Uno's TX through 1 kohm to CHB, its GND to the AGND below CHB"
        ),
    )
    parser.addoption(
        "--both-grounded",
        action="store_true",
        default=False,
        help=(
            "both analog inputs are tied to ground, enabling the cross-channel "
            "calibration checks; incompatible with the loopback wiring"
        ),
    )


@pytest.fixture(autouse=True)
def _hermetic_units(request, monkeypatch):
    """Point ``BITSCOPE_UNITS`` at an empty units file, so no test sees the bench's.

    Hardware tests are exempt: they run against the real unit and select the
    real file themselves.
    """
    if request.node.get_closest_marker("hardware"):
        return
    monkeypatch.setenv("BITSCOPE_UNITS", str(FIXTURES / "units" / "none.yaml"))


@pytest.fixture
def unit1_model() -> DeviceModel:
    """Return unit 1 (``BSVXIUHK``) resolved from ``bench/units.yaml``.

    Reads the file by explicit path, not through the environment, so it is
    unaffected by the hermetic fixture.
    """
    units = load_units(REPO / "bench" / "units.yaml")
    return resolve_model(identify("BS001003"), "BSVXIUHK", units)


class FrozenClock:
    """A monotonic clock that runs fast, so deadlines expire without real waiting.

    Each reading advances the clock by ``tick``. That matters: a real serial
    ``read`` blocks up to its own timeout, but :class:`FakeLink` returns
    immediately, so a deadline loop driven by a genuinely frozen clock would spin
    forever. Use :meth:`advance` to jump the clock explicitly.
    """

    def __init__(self, start: float = 0.0, tick: float = 0.01):
        self.now = start
        self.tick = tick

    def __call__(self) -> float:
        value = self.now
        self.now += self.tick
        return value

    def advance(self, seconds: float) -> None:
        self.now += seconds


def parse_transcript(path: pathlib.Path) -> list[tuple[bytes, list[bytes]]]:
    """Turn a recorded spike transcript into a :class:`FakeLink` script.

    Transcript lines look like ``--> b'21@p'`` and ``<-- b'2'``. Consecutive
    receive lines following a transmit line become that step's response chunks,
    preserving the original fragmentation -- which is the point, since
    fragmentation is what provoked the C-5 over-read bug.
    """
    script: list[tuple[bytes, list[bytes]]] = []
    for raw in path.read_text().splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("-->"):
            script.append((ast.literal_eval(line[3:].strip()), []))
        elif line.startswith("<--"):
            if not script:
                raise AssertionError(f"{path.name}: reply before any command")
            script[-1][1].append(ast.literal_eval(line[3:].strip()))
        else:
            # hello_bs10u.py writes a timestamp column; tolerate it.
            parts = line.split(None, 2)
            if len(parts) == 3 and parts[1] in {"-->", "<--"}:
                payload = ast.literal_eval(parts[2])
                if parts[1] == "-->":
                    script.append((payload, []))
                else:
                    script[-1][1].append(payload)
    return script


@pytest.fixture
def clock() -> FrozenClock:
    return FrozenClock()


@pytest.fixture
def register_read_script() -> list[tuple[bytes, list[bytes]]]:
    """Return the real Phase 0b register-probe exchange, recorded from hardware."""
    return parse_transcript(FIXTURES / "phase0b_register_read.txt")


@pytest.fixture
def bench_contact_script() -> list[tuple[bytes, list[bytes]]]:
    """Return the real Phase 0 reset-and-identify exchange, recorded from hardware."""
    return parse_transcript(FIXTURES / "phase0_bench_contact.txt")


def vm_from_script(script, **kwargs) -> tuple[VirtualMachine, FakeLink]:
    """Build a VirtualMachine over a scripted link."""
    link = FakeLink(script)
    transport = Transport(link, reset_settle=0.1, **kwargs)
    return VirtualMachine(transport), link


def script_capture(
    *,
    revision: str | None = "BS001003",
    samples: Sequence[int],
    model: DeviceModel | None = None,
    channels: Sequence[str] = ("A",),
    period_s: float = 1e-3,
    nsamples: int = 1000,
    trigger: str | None = None,
    trigger_level: float = 0.5,
    trigger_falling: bool = False,
    trigger_position: float = 0.25,
    timeout_s: float | None = None,
    converter_lo: float | None = None,
    converter_hi: float | None = None,
    awg_running: bool = False,
    analog_filter: bool = True,
    cause: TraceStatus = TraceStatus.Done,
    timestamp: int = 0,
    warm_up: bool = False,
) -> list[tuple[bytes, list[bytes]]]:
    r"""Build a :class:`FakeLink` script for one complete capture exchange.

    Replays what ``bitscope.capture._capture_once`` sends: the configuration
    batch with ``>UD`` folded in, the trace status and buffer address replies,
    then per channel the dump-register batch with ``>`` and the binary ``A``
    dump. The register values come from the same ``_configure_registers`` and
    ``_dump_registers`` the driver calls, compiled by
    :func:`~bitscope.vm.encode_writes`; this builder owns only the command
    sequence and the replies. Keyword arguments after ``model`` are those of
    :func:`bitscope.capture.capture`, so a dict of the arguments a ``Scope``
    passed to it can be splatted straight in.

    Parameters
    ----------
    revision : str or None
        Prepend the ``?`` identification step answering with this revision, as
        constructing a ``Scope`` issues it. ``None`` omits it --- for a second
        capture on the same link, since the virtual machine caches its model.
    samples : sequence of int
        Raw counts each channel's dump returns, cycled to fill the dump. Values
        are taken modulo the sample width (one byte in the fast modes, two in
        the macro modes, which are offset-binary here as on the wire).
    model : DeviceModel, optional
        The model the capture will be planned against --- its clock decides the
        timebase registers. Defaults to ``identify(revision)``.
    cause : TraceStatus
        Why the trace stopped. Must not be ``Wait``.
    timestamp : int
        Device timestamp reported with the status.

    Returns
    -------
    list of tuple
        ``(expected_write, response_chunks)`` steps.

    Notes
    -----
    The reply framing --- ``<status>\r<timestamp>\r<address>\r`` after the
    ``>UD`` echo, with no leading empty field --- is derived from what
    ``VirtualMachine.trace_status`` and ``read_reply_int`` parse, **not** from a
    recorded hardware transcript. It proves the driver consistent with itself,
    not with the device.

    ``warm_up=True`` prefixes what a dual-channel capture does on entry
    (JOURNAL C-13, C-47): a short free-running capture with the driver's
    ``_warm_up_registers`` --- whose contents a test pins separately --- and a
    2-sample dump of channel 0.
    """
    if cause is TraceStatus.Wait:
        raise ValueError("the final status of a trace cannot be Wait")
    if model is None:
        model = identify(revision or "BS001003")
    requested = sorted(c.upper() for c in channels)
    trigger_channel = (trigger or requested[0]).upper()
    plan = plan_capture(
        model,
        period_s=period_s,
        nsamples=nsamples,
        analog_channels=len(requested),
        trigger_position=trigger_position,
    )
    registers = _configure_registers(
        model,
        plan,
        requested=requested,
        trigger_channel=trigger_channel,
        trigger_level=trigger_level,
        trigger_falling=trigger_falling,
        timeout_s=timeout_s,
        converter_lo=converter_lo,
        converter_hi=converter_hi,
        awg_running=awg_running,
        analog_filter=analog_filter,
    )

    script: list[tuple[bytes, list[bytes]]] = []
    if revision is not None:
        script.append((b"?", [b"?\r" + revision.encode("ascii") + b"\r"]))
    if warm_up:
        from bitscope.capture import _warm_up_registers

        warm = encode_writes(_warm_up_registers(model, plan, registers)) + b">UD"
        script.append((warm, [warm, f"1\r0\r{plan.nsamples:x}\r".encode("ascii")]))
        width = plan.mode.sample_width
        dump = (
            encode_writes(
                _dump_registers(
                    plan,
                    address=plan.nsamples - plan.nsamples % 2,
                    buffer_width=model.get("capture_buffer_bytes") // width,
                    dump_channel=0,
                    per_channel=2,
                )
            )
            + b">"
        )
        script.append((dump, [dump]))
        script.append((b"A", [b"A", bytes(2 * width)]))
    configure = encode_writes(registers) + b">UD"
    # The buffer address the trace ends at; one record past zero keeps the dump's
    # start address at zero. Dual captures align it down to even, as the driver does.
    address = plan.nsamples
    status = f"{int(cause):x}\r{timestamp:x}\r{address:x}\r".encode("ascii")
    script.append((configure, [configure, status]))

    width = plan.mode.sample_width
    buffer_width = model.get("capture_buffer_bytes") // width
    per_channel = plan.nsamples // len(requested)
    aligned = address - address % 2 if len(requested) == 2 else address
    counts = list(itertools.islice(itertools.cycle(samples), per_channel))
    if width == 1:
        data = bytes(c & 0xFF for c in counts)
    else:
        # decode_samples reads big-endian signed and adds 32768.
        data = b"".join(((c - 32768) & 0xFFFF).to_bytes(2, "big") for c in counts)
    for dump_channel in range(len(requested)):
        dump = (
            encode_writes(
                _dump_registers(
                    plan,
                    address=aligned,
                    buffer_width=buffer_width,
                    dump_channel=dump_channel,
                    per_channel=per_channel,
                )
            )
            + b">"
        )
        script.append((dump, [dump]))
        script.append((b"A", [b"A", data]))
    return script


def script_logic_capture(
    *,
    revision: str | None = "BS001003",
    samples: Sequence[int],
    model: DeviceModel | None = None,
    cause: TraceStatus = TraceStatus.Done,
    timestamp: int = 0,
    period_s: float = 1e-3,
    nsamples: int = 1000,
    trigger=None,
    trigger_falling: bool = False,
    trigger_position: float = 0.25,
    trigger_idle_s: float | None = None,
    timeout_s: float | None = 0.1,
    awg_running: bool = False,
    address: int | None = None,
) -> list[tuple[bytes, list[bytes]]]:
    """Build a :class:`FakeLink` script for one logic capture exchange.

    The logic counterpart of :func:`script_capture`: the configuration batch
    with ``>UD``, the trace status and address, then the Raw dump of one byte
    per sample. Registers come from the driver's own ``_logic_setup`` and
    ``_dump_registers``; the reply framing carries the same caveat as
    :func:`script_capture` --- consistent with the driver, not recorded from
    the device. ``address`` is the buffer address the trace reports ending
    at; the default, ``nsamples``, keeps the dump from wrapping.
    """
    from bitscope.capture import _logic_setup

    if cause is TraceStatus.Wait:
        raise ValueError("the final status of a trace cannot be Wait")
    if model is None:
        model = identify(revision or "BS001003")
    plan, registers, _ = _logic_setup(
        model,
        period_s=period_s,
        nsamples=nsamples,
        trigger=trigger,
        trigger_falling=trigger_falling,
        trigger_position=trigger_position,
        trigger_idle_s=trigger_idle_s,
        timeout_s=timeout_s,
        awg_running=awg_running,
    )
    script: list[tuple[bytes, list[bytes]]] = []
    if revision is not None:
        script.append((b"?", [b"?\r" + revision.encode("ascii") + b"\r"]))
    configure = encode_writes(registers) + b">UD"
    address = plan.nsamples if address is None else address
    status = f"{int(cause):x}\r{timestamp:x}\r{address:x}\r".encode("ascii")
    script.append((configure, [configure, status]))
    dump = (
        encode_writes(
            _dump_registers(
                plan,
                address=address,
                buffer_width=model.get("capture_buffer_bytes"),
                dump_channel=0,
                per_channel=plan.nsamples,
            )
        )
        + b">"
    )
    counts = list(itertools.islice(itertools.cycle(samples), plan.nsamples))
    script.append((dump, [dump]))
    script.append((b"A", [b"A", bytes(c & 0xFF for c in counts)]))
    return script


def script_mixed_capture(
    *,
    revision: str | None = "BS001003",
    analog_samples: Mapping[str, Sequence[int]] | Sequence[Mapping[str, Sequence[int]]],
    logic_samples: Sequence[int] | Sequence[Sequence[int]],
    captures: int = 1,
    model: DeviceModel | None = None,
    cause: TraceStatus = TraceStatus.Done,
    timestamp: int = 0,
    address: int | None = None,
    **request,
) -> list[tuple[bytes, list[bytes]]]:
    """Build a :class:`FakeLink` script for ``captures`` mixed capture exchanges.

    Each exchange: the configuration batch with ``>UD``, the trace status and
    address, then one Raw dump per analog channel (``DumpChan`` 0, 1) and one
    for logic (``DumpChan`` 128), all from the same start in a **6144-sample
    ring** --- written here as a literal, not read from the driver, so a driver
    that wraps at the wrong size fails against it. ``analog_samples`` and
    ``logic_samples`` may be lists, one per exchange, to tell a discarded
    warm-up from the capture that counts. ``request`` takes
    :func:`bitscope.capture.capture_mixed`'s own arguments.
    """
    import inspect

    from bitscope.capture import _mixed_setup, capture_mixed

    if cause is TraceStatus.Wait:
        raise ValueError("the final status of a trace cannot be Wait")
    if model is None:
        model = identify(revision or "BS001003")
    # The driver's own defaults, so a test passes only what it varies.
    defaults = {
        name: parameter.default
        for name, parameter in inspect.signature(capture_mixed).parameters.items()
        if name != "vm"
    }
    request = {**defaults, **request}
    plan, registers, _kind = _mixed_setup(model, **request)
    channels = sorted(c.upper() for c in request.get("channels", ("A", "B")))
    per = plan.nsamples // len(channels)
    if isinstance(analog_samples, Mapping):
        analog_samples = [analog_samples] * captures
    if logic_samples and not isinstance(logic_samples[0], Sequence):
        logic_samples = [logic_samples] * captures
    end = plan.nsamples if address is None else address
    end -= end % 2 if len(channels) == 2 else 0
    script: list[tuple[bytes, list[bytes]]] = []
    if revision is not None:
        script.append((b"?", [b"?\r" + revision.encode("ascii") + b"\r"]))
    from bitscope.capture import _mixed_warm_up_registers

    for k in range(captures):
        # Of two exchanges, the first is the driver's free-running warm-up.
        staged = (
            _mixed_warm_up_registers(model, plan, registers) if k < captures - 1 else registers
        )
        configure = encode_writes(staged) + b">UD"
        reported = plan.nsamples if address is None else address
        status = f"{int(cause):x}\r{timestamp:x}\r{reported:x}\r".encode("ascii")
        script.append((configure, [configure, status]))
        if k < captures - 1:
            # The warm-up dumps two samples of channel 0 --- the dump, not the
            # capture, settles the channel order (2026-12-20).
            dumps = [(0, "warm-up", 2, [0])]
        else:
            dumps = [(i, c, per, analog_samples[k][c]) for i, c in enumerate(channels)]
            dumps.append((128, "logic", plan.nsamples, logic_samples[k]))
        for dump_chan, _name, count, values in dumps:
            dump = (
                encode_writes(
                    {
                        "SampleAddress": (end - plan.nsamples) % 6144,
                        "DumpMode": 0,
                        "DumpChan": dump_chan,
                        "DumpCount": count,
                        "DumpRepeat": 1,
                        "DumpSend": 1,
                        "DumpSkip": 0,
                    }
                )
                + b">"
            )
            data = list(itertools.islice(itertools.cycle(values), count))
            script.append((dump, [dump]))
            script.append((b"A", [b"A", bytes(v & 0xFF for v in data)]))
    return script


def resolve_hardware_port(explicit: str | None, serial: str | None) -> str:
    """Resolve the hardware tier's device node: port, else serial, else discovery.

    Skips when no BitScope is attached; fails, naming them, when several are
    attached and neither argument chose one --- no unit is ever opened by default.

    Parameters
    ----------
    explicit : str or None
        The ``--port`` value.
    serial : str or None
        The ``--serial`` value.

    Returns
    -------
    str
        The device node to open.
    """
    if explicit and serial:
        pytest.fail("--port and --serial both choose the unit; give one")
    if explicit:
        return explicit
    from bitscope.transport import SerialLink

    found = SerialLink.ports()
    if serial:
        for info in found:
            if info.serial_number == serial:
                return info.device
        pytest.skip(f"no BitScope with serial {serial!r} attached")
    if not found:
        pytest.skip("no BitScope attached")
    if len(found) > 1:
        listed = ", ".join(f"{i.device} ({i.serial_number or 'no serial'})" for i in found)
        pytest.fail(f"{len(found)} BitScopes attached: {listed}. Pass --serial or --port")
    return found[0].device


@pytest.fixture
def port(request: pytest.FixtureRequest) -> str:
    """Device node of the unit under test; see :func:`resolve_hardware_port`."""
    pytest.importorskip("serial")
    return resolve_hardware_port(
        request.config.getoption("--port"), request.config.getoption("--serial")
    )


@pytest.fixture
def logic_bench(request: pytest.FixtureRequest) -> None:
    """Skip unless the Phase 9 logic wiring is declared present.

    Declared rather than detected, like :func:`both_grounded`: a static-high
    pin and an open one look alike to a probe that does not know which is
    which. The wiring is in ARCHITECTURE, "Logic capture, measured".
    """
    if not request.config.getoption("--logic-bench"):
        pytest.skip("needs --logic-bench: AWG to L0, +3.3 V to L1 and L6, via 1 kohm")


@pytest.fixture
def mixed_bench(request: pytest.FixtureRequest) -> None:
    """Skip unless the mixed bench (on top of the logic and UART benches) is declared."""
    if not request.config.getoption("--mixed-bench"):
        pytest.skip(
            "needs --mixed-bench: the loopback on A, the logic and UART benches, "
            "and Uno TX -> 1k -> CHB"
        )


@pytest.fixture(scope="module")
def uart_burst(request: pytest.FixtureRequest):
    """Yield the Uno UART fixture, skipping unless ``--uart-bench`` names its port.

    A Uno that is there but not running the sketch is a failure, not a skip:
    the flag declares the bench ready. The error names the upload command.
    """
    import importlib.util

    port = request.config.getoption("--uart-bench")
    if not port:
        pytest.skip("needs --uart-bench=<uno port>: bench/arduino/uart_burst, D1 -> 1k -> L4")
    path = pathlib.Path(__file__).resolve().parent.parent / "bench" / "uart_burst.py"
    spec = importlib.util.spec_from_file_location("bench_uart_burst", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    fixture = module.UartBurst(port)
    try:
        yield fixture
    finally:
        fixture.close()


@pytest.fixture
def both_grounded(request: pytest.FixtureRequest) -> None:
    """Skip unless both analog inputs are tied to ground.

    The cross-channel calibration checks need wiring the rest of the tier does
    not: no generator loopback, both inputs at zero. Declared with a flag rather
    than detected, for the same reason as :func:`loopback_channel` --- a rig that
    is merely miswired would otherwise be indistinguishable from a correct one,
    and these tests would pass on a bench where nothing was connected at all.
    """
    if not request.config.getoption("--both-grounded"):
        pytest.skip("needs --both-grounded: tie both analog inputs to ground")


@pytest.fixture
def loopback_channel(request: pytest.FixtureRequest) -> str:
    """Analog channel the generator is physically jumpered to.

    The hardware tier depends on wiring. Rather than auto-detecting which
    channel carries a signal --- which would silently pass a miswired rig ---
    the expected channel is declared and a flat capture fails loudly.
    """
    return request.config.getoption("--loopback-channel")


#: Power-on values, measured from a freshly power-cycled unit and recorded in
#: ``tests/fixtures/power_on_registers.txt``. ``!`` does not restore them --
#: register state is volatile RAM, and only a USB power cycle is a true reset --
#: so the hardware fixture writes them back explicitly between tests.
#:
#: This is a deliberately **curated subset**. The full power-on state is known,
#: but restoring all of it would mean writing the PLL (``PrimaryClockN/M``),
#: the peripheral pin select (``Map0..Map7``) and the clock generator control
#: registers. Those are the registers with real electrical consequences, and
#: nothing in the test suite has any business touching them.
IDLE_STATE = {
    "ClockTicks": 20,
    "ClockScale": 1,
    "TraceMode": 0,
    "TraceOption": 70,
    "BufferMode": 0,
    "DumpMode": 0,
    "KitchenSinkA": 0,
    "KitchenSinkB": 0,
}


@pytest.fixture
def device(port: str):
    """Yield a VirtualMachine talking to real hardware. Hardware tier only.

    Restores :data:`IDLE_STATE` before and after each test. ``reset()`` alone is
    not enough: it resynchronises framing but leaves registers untouched, so
    tests would otherwise leak state into one another.
    """
    serial = pytest.importorskip("serial")
    from bitscope.transport import SerialLink

    try:
        link = SerialLink(port)
    except serial.SerialException as exc:  # pragma: no cover - environment dependent
        pytest.skip(f"no BS10U on {port}: {exc}")

    vm = VirtualMachine(Transport(link))
    vm.reset()
    vm.set_registers(**IDLE_STATE)
    yield vm
    vm.reset()
    vm.set_registers(**IDLE_STATE)
    vm.close()
