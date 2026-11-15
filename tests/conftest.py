"""Shared fixtures.

The protocol tier runs entirely against :class:`~bitscope.transport.FakeLink`,
including replays of byte transcripts actually recorded from a BS10U. The
hardware tier is opt-in via ``-m hardware``.
"""

from __future__ import annotations

import ast
import itertools
import math
import pathlib
from typing import TYPE_CHECKING

import pytest

from bitscope.capture import (
    DumpMode,
    KitchenSinkA,
    KitchenSinkB,
    SpockOption,
    TraceStatus,
    plan_capture,
)
from bitscope.models import DeviceModel, identify
from bitscope.transport import FakeLink, Transport
from bitscope.units import load_units, resolve_model
from bitscope.vm import VirtualMachine, encode_writes

if TYPE_CHECKING:
    from collections.abc import Sequence

FIXTURES = pathlib.Path(__file__).parent / "fixtures"
REPO = pathlib.Path(__file__).parent.parent

#: Device node for the hardware tier. Overridden with --port.
DEFAULT_PORT = "/dev/cu.usbserial-BSVXIUHK"


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--port",
        action="store",
        default=DEFAULT_PORT,
        help="serial device node for hardware-in-the-loop tests",
    )
    parser.addoption(
        "--loopback-channel",
        action="store",
        default="A",
        choices=("A", "B"),
        help="analog channel the generator output is jumpered to",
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
) -> list[tuple[bytes, list[bytes]]]:
    """Build a :class:`FakeLink` script for one complete capture exchange.

    Replays, register for register, what ``bitscope.capture._capture_once``
    sends: the configuration batch compiled by
    :func:`~bitscope.vm.encode_writes` with ``>UD`` folded in, the trace status
    and buffer address replies, then per channel the dump-register batch with
    ``>`` and the binary ``A`` dump. Keyword arguments after ``model`` are
    those of :func:`bitscope.capture.capture`, so a dict of the arguments a
    ``Scope`` passed to it can be splatted straight in.

    The register sequence is a **copy**, not a call into the code under test:
    a change to ``_capture_once``'s writes makes a script built here stop
    matching, which is the point.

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
    A dual-channel capture entered from a single-channel one is taken twice
    (JOURNAL C-13); script that by appending a second exchange built with
    ``revision=None``.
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
    if converter_lo is None:
        converter_lo = model.get("converter_lo_power_on", 0.0757598876953125)
    if converter_hi is None:
        converter_hi = model.get("converter_hi_power_on", 0.924224853515625)
    if trigger_channel == "A":
        spock = SpockOption.TriggerTypeHardwareComparator | SpockOption.TriggerSourceA
        trigger_logic = 0x80
        kitchen_a = KitchenSinkA.ChannelAComparatorEnable
    else:
        spock = SpockOption.TriggerTypeHardwareComparator | SpockOption.TriggerSourceB
        trigger_logic = 0x40
        kitchen_a = KitchenSinkA.ChannelBComparatorEnable
    if trigger_falling:
        spock |= SpockOption.TriggerInvert
    kitchen_b = KitchenSinkB.AnalogFilterEnable if analog_filter else 0
    if awg_running:
        kitchen_b |= KitchenSinkB.WaveformGeneratorEnable
    timeout_ticks = 0
    if timeout_s is not None:
        clock_rate = model.get("primary_clock_rate_hz")
        tail_samples = plan.trigger_intro + plan.trigger_outro + plan.trace_outro + 2
        tail_s = tail_samples * plan.clock_ticks * plan.clock_scale / clock_rate
        timeout_ticks = math.ceil((tail_s + timeout_s) / (256 / clock_rate))

    script: list[tuple[bytes, list[bytes]]] = []
    if revision is not None:
        script.append((b"?", [b"?\r" + revision.encode("ascii") + b"\r"]))
    configure = (
        encode_writes(
            {
                "TraceMode": plan.mode.trace_mode,
                "BufferMode": plan.mode.buffer_mode,
                "SampleAddress": 0,
                "ClockTicks": plan.clock_ticks,
                "ClockScale": plan.clock_scale,
                "TriggerLevel": trigger_level,
                "TriggerLogic": trigger_logic,
                "TriggerMask": 0xFF ^ trigger_logic,
                "TraceIntro": plan.trace_intro,
                "TraceOutro": plan.trace_outro,
                "TraceDelay": 0,
                "Timeout": timeout_ticks,
                "TriggerIntro": plan.trigger_intro // 2,
                "TriggerOutro": plan.trigger_outro // 2,
                "Prelude": 0,
                "SpockOption": spock,
                "ConverterLo": converter_lo,
                "ConverterHi": converter_hi,
                "KitchenSinkA": kitchen_a,
                "KitchenSinkB": kitchen_b,
                "AnalogEnable": sum(1 << (ord(c) - ord("A")) for c in requested),
                "DigitalEnable": 0x00,
            }
        )
        + b">UD"
    )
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
                {
                    "SampleAddress": (aligned - plan.nsamples) % buffer_width,
                    "DumpMode": DumpMode.Native if width == 2 else DumpMode.Raw,
                    "DumpChan": dump_channel,
                    "DumpCount": per_channel,
                    "DumpRepeat": 1,
                    "DumpSend": 1,
                    "DumpSkip": 0,
                }
            )
            + b">"
        )
        script.append((dump, [dump]))
        script.append((b"A", [b"A", data]))
    return script


@pytest.fixture
def port(request: pytest.FixtureRequest) -> str:
    return request.config.getoption("--port")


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
