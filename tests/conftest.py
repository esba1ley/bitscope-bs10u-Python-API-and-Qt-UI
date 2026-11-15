"""Shared fixtures.

The protocol tier runs entirely against :class:`~bitscope.transport.FakeLink`,
including replays of byte transcripts actually recorded from a BS10U. The
hardware tier is opt-in via ``-m hardware``.
"""

from __future__ import annotations

import ast
import pathlib

import pytest

from bitscope.models import DeviceModel, identify
from bitscope.transport import FakeLink, Transport
from bitscope.units import load_units, resolve_model
from bitscope.vm import VirtualMachine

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
